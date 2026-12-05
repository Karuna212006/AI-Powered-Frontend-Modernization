import fs from "node:fs";
import path from "node:path";
import {
  Node,
  Project,
  SyntaxKind,
  type ArrowFunction,
  type FunctionDeclaration,
  type FunctionExpression,
  type SourceFile,
  type Type,
  type VariableDeclaration,
} from "ts-morph";
import { detectFramework } from "./frameworkDetector.js";
import { extractDesignTokens } from "./tokenExtractor.js";
import type {
  ComponentDependencyEdge,
  DiscoveredComponent,
  PropDefinition,
  RepositoryAnalysisReport,
} from "./types.js";

const IGNORED_DIRS = new Set(["node_modules", ".git", "dist", "build", ".venv", "coverage"]);
const TEST_FILE_RE = /\.(test|spec)\.(ts|tsx|js|jsx)$/i;
const SOURCE_FILE_RE = /\.(tsx|jsx|ts|js)$/i;

function isPascalCase(name: string): boolean {
  return /^[A-Z][A-Za-z0-9]*$/.test(name);
}

function walkSourceFiles(dir: string, acc: string[] = []): string[] {
  if (!fs.existsSync(dir)) return acc;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (IGNORED_DIRS.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkSourceFiles(full, acc);
    } else if (entry.isFile() && SOURCE_FILE_RE.test(entry.name)) {
      acc.push(full);
    }
  }
  return acc;
}

function containsJsx(node: Node): boolean {
  return (
    node.getDescendantsOfKind(SyntaxKind.JsxElement).length > 0 ||
    node.getDescendantsOfKind(SyntaxKind.JsxSelfClosingElement).length > 0 ||
    node.getDescendantsOfKind(SyntaxKind.JsxFragment).length > 0
  );
}

function extractJsxUsages(node: Node): string[] {
  const tags = new Set<string>();
  for (const el of node.getDescendantsOfKind(SyntaxKind.JsxOpeningElement)) {
    const name = el.getTagNameNode().getText().split(".")[0];
    if (isPascalCase(name)) tags.add(name);
  }
  for (const el of node.getDescendantsOfKind(SyntaxKind.JsxSelfClosingElement)) {
    const name = el.getTagNameNode().getText().split(".")[0];
    if (isPascalCase(name)) tags.add(name);
  }
  return Array.from(tags).sort();
}

function extractHooks(node: Node): string[] {
  const hooks = new Set<string>();
  for (const call of node.getDescendantsOfKind(SyntaxKind.CallExpression)) {
    const exprText = call.getExpression().getText();
    const ident = exprText.split(".").pop() ?? "";
    if (/^use[A-Z][A-Za-z0-9]*$/.test(ident)) {
      hooks.add(ident);
    }
  }
  return Array.from(hooks).sort();
}

function extractPropsFromType(type: Type): { propsTypeName: string | null; props: PropDefinition[] } {
  const symbol = type.getSymbol() ?? type.getAliasSymbol();
  const propsTypeName = symbol ? symbol.getName() : null;
  const cleanTypeName = propsTypeName && propsTypeName !== "__type" ? propsTypeName : null;

  const props: PropDefinition[] = [];
  for (const propSym of type.getProperties()) {
    const name = propSym.getName();
    if (name.startsWith("__")) continue;
    const decl = propSym.getValueDeclaration() ?? propSym.getDeclarations()[0];
    let typeStr = "unknown";
    if (decl) {
      typeStr = propSym.getTypeAtLocation(decl).getText(decl);
    }
    props.push({
      name,
      type: typeStr,
      required: !propSym.isOptional(),
    });
  }
  return { propsTypeName: cleanTypeName, props };
}

function extractComponentProps(
  fnNode: FunctionDeclaration | ArrowFunction | FunctionExpression,
  varDecl?: VariableDeclaration,
): { propsTypeName: string | null; props: PropDefinition[] } {
  const params = fnNode.getParameters();
  const firstParam = params[0];

  // 1. Explicit parameter type annotation: (props: MyProps) or ({ a }: MyProps)
  if (firstParam && firstParam.getTypeNode()) {
    const paramType = firstParam.getType();
    if (paramType.getProperties().length > 0 && !paramType.isAny() && !paramType.isUnknown()) {
      return extractPropsFromType(paramType);
    }
  }

  // 2. Variable declaration type annotation: const Comp: React.FC<MyProps> = ({ a }) => ...
  if (varDecl) {
    const varType = varDecl.getType();
    const typeArgs = varType.getTypeArguments();
    if (typeArgs.length > 0 && typeArgs[0].getProperties().length > 0) {
      return extractPropsFromType(typeArgs[0]);
    }
    const typeNode = varDecl.getTypeNode();
    if (typeNode && Node.isTypeReference(typeNode)) {
      const argNodes = typeNode.getTypeArguments();
      if (argNodes.length > 0) {
        const resolved = argNodes[0].getType();
        if (resolved.getProperties().length > 0 && !resolved.isAny() && !resolved.isUnknown()) {
          return extractPropsFromType(resolved);
        }
      }
    }
  }

  // 3. Inferred/destructured parameter fallback without explicit annotation
  if (firstParam) {
    const paramType = firstParam.getType();
    if (paramType.getProperties().length > 0 && !paramType.isAny() && !paramType.isUnknown()) {
      return extractPropsFromType(paramType);
    }
  }

  return { propsTypeName: null, props: [] };
}

function unwrapComponentFunction(
  initializer: Node | undefined,
): ArrowFunction | FunctionExpression | null {
  if (!initializer) return null;
  if (Node.isArrowFunction(initializer) || Node.isFunctionExpression(initializer)) {
    return initializer;
  }
  if (Node.isCallExpression(initializer)) {
    const callee = initializer.getExpression().getText();
    if (callee.endsWith("memo") || callee.endsWith("forwardRef")) {
      const firstArg = initializer.getArguments()[0];
      if (firstArg && (Node.isArrowFunction(firstArg) || Node.isFunctionExpression(firstArg))) {
        return firstArg;
      }
    }
  }
  return null;
}

function classifyCategory(relPath: string, name: string): DiscoveredComponent["category"] {
  const lowerPath = relPath.toLowerCase();
  const lowerName = name.toLowerCase();
  if (lowerPath.includes("/pages/") || lowerPath.includes("/routes/") || lowerName.endsWith("page")) {
    return "page";
  }
  if (lowerPath.includes("/layouts/") || lowerName.includes("layout") || lowerName === "appshell") {
    return "layout";
  }
  if (lowerPath.includes("/components/ui/") || lowerPath.includes("/shared/")) {
    return "reusable";
  }
  return "component";
}

function getExportKind(sf: SourceFile, name: string, isInlineDefault: boolean, isInlineNamed: boolean): "named" | "default" | "both" | null {
  let hasNamed = isInlineNamed;
  let hasDefault = isInlineDefault;

  const defaultExport = sf.getDefaultExportSymbol();
  if (defaultExport) {
    const aliased = defaultExport.getAliasedSymbol();
    if (defaultExport.getName() === name || aliased?.getName() === name) {
      hasDefault = true;
    }
  }

  for (const exp of sf.getExportedDeclarations().keys()) {
    if (exp === name) hasNamed = true;
    if (exp === "default" && !hasDefault) {
      const decls = sf.getExportedDeclarations().get("default") ?? [];
      if (decls.some((d) => d.getText().includes(name))) {
        hasDefault = true;
      }
    }
  }

  if (hasNamed && hasDefault) return "both";
  if (hasDefault) return "default";
  if (hasNamed) return "named";
  return null;
}

export function analyzeRepository(repoRoot: string): RepositoryAnalysisReport {
  const resolvedRoot = path.resolve(repoRoot);
  const framework = detectFramework(resolvedRoot);
  const designTokens = extractDesignTokens(resolvedRoot);

  const allFiles = walkSourceFiles(resolvedRoot);
  const testFiles = allFiles.filter((f) => TEST_FILE_RE.test(f));
  const appFiles = allFiles.filter((f) => !TEST_FILE_RE.test(f));

  const tsConfigPath = path.join(resolvedRoot, "tsconfig.json");
  const project = fs.existsSync(tsConfigPath)
    ? new Project({ tsConfigFilePath: tsConfigPath, skipAddingFilesFromTsConfig: true })
    : new Project({ compilerOptions: { allowJs: true, jsx: 4 } });

  const sourceFiles = appFiles.map((file) => project.addSourceFileAtPath(file));
  const testContents = testFiles.map((f) => ({
    relPath: path.relative(resolvedRoot, f).replace(/\\/g, "/"),
    content: fs.readFileSync(f, "utf-8"),
  }));

  const components: DiscoveredComponent[] = [];
  const fileImportsMap = new Map<string, Array<{ specifier: string; importedNames: string[] }>>();

  for (const sf of sourceFiles) {
    const relPath = path.relative(resolvedRoot, sf.getFilePath()).replace(/\\/g, "/");
    const imports: string[] = [];
    const styles: string[] = [];
    const importDetails: Array<{ specifier: string; importedNames: string[] }> = [];

    for (const imp of sf.getImportDeclarations()) {
      const spec = imp.getModuleSpecifierValue();
      imports.push(spec);
      if (/\.(css|scss|sass|less)$/i.test(spec)) {
        styles.push(spec);
      }
      const importedNames: string[] = [];
      const defaultImp = imp.getDefaultImport();
      if (defaultImp) importedNames.push(defaultImp.getText());
      for (const named of imp.getNamedImports()) {
        importedNames.push(named.getName());
      }
      importDetails.push({ specifier: spec, importedNames });
    }
    fileImportsMap.set(relPath, importDetails);

    const discoveredInFile = new Set<string>();

    // 1. Function declarations
    for (const fn of sf.getFunctions()) {
      const fnName = fn.getName() ?? (fn.isDefaultExport() ? path.basename(relPath, path.extname(relPath)) : null);
      if (!fnName || !isPascalCase(fnName) || !containsJsx(fn)) continue;

      const exportType = getExportKind(sf, fnName, fn.isDefaultExport(), fn.isExported() && !fn.isDefaultExport());
      if (!exportType || discoveredInFile.has(fnName)) continue;
      discoveredInFile.add(fnName);

      const { propsTypeName, props } = extractComponentProps(fn);
      const matchedTests = testContents
        .filter((t) => t.content.includes(fnName))
        .map((t) => t.relPath);

      components.push({
        name: fnName,
        filePath: relPath,
        framework: framework.framework === "unknown" ? "react" : framework.framework,
        exportType,
        category: classifyCategory(relPath, fnName),
        propsTypeName,
        props,
        hooks: extractHooks(fn),
        imports,
        styles,
        jsxUsages: extractJsxUsages(fn).filter((tag) => tag !== fnName),
        testFiles: matchedTests,
      });
    }

    // 2. Variable declarations (arrow functions, React.FC, memo, forwardRef)
    for (const varStmt of sf.getVariableStatements()) {
      for (const decl of varStmt.getDeclarations()) {
        const name = decl.getName();
        if (!isPascalCase(name) || discoveredInFile.has(name)) continue;
        const fnExpr = unwrapComponentFunction(decl.getInitializer());
        if (!fnExpr || !containsJsx(fnExpr)) continue;

        const exportType = getExportKind(sf, name, false, varStmt.isExported());
        if (!exportType) continue;
        discoveredInFile.add(name);

        const { propsTypeName, props } = extractComponentProps(fnExpr, decl);
        const matchedTests = testContents
          .filter((t) => t.content.includes(name))
          .map((t) => t.relPath);

        components.push({
          name,
          filePath: relPath,
          framework: framework.framework === "unknown" ? "react" : framework.framework,
          exportType,
          category: classifyCategory(relPath, name),
          propsTypeName,
          props,
          hooks: extractHooks(fnExpr),
          imports,
          styles,
          jsxUsages: extractJsxUsages(fnExpr).filter((tag) => tag !== name),
          testFiles: matchedTests,
        });
      }
    }
  }

  // Build dependency edges between discovered components
  const compByName = new Map<string, DiscoveredComponent[]>();
  const compByFile = new Map<string, DiscoveredComponent[]>();
  for (const comp of components) {
    compByName.set(comp.name, [...(compByName.get(comp.name) ?? []), comp]);
    compByFile.set(comp.filePath, [...(compByFile.get(comp.filePath) ?? []), comp]);
  }

  const dependencies: ComponentDependencyEdge[] = [];
  const edgeKeys = new Set<string>();

  for (const comp of components) {
    const impDetails = fileImportsMap.get(comp.filePath) ?? [];
    for (const imp of impDetails) {
      if (!imp.specifier.startsWith(".") && !imp.specifier.startsWith("@/")) continue;

      let resolvedCandidates: DiscoveredComponent[] = [];
      if (imp.specifier.startsWith(".")) {
        const base = path.posix.normalize(path.posix.join(path.posix.dirname(comp.filePath), imp.specifier));
        for (const [fPath, fileComps] of compByFile.entries()) {
          const withoutExt = fPath.replace(/\.(tsx|jsx|ts|js)$/i, "");
          if (withoutExt === base || withoutExt === `${base}/index`) {
            resolvedCandidates.push(...fileComps);
          }
        }
      } else if (imp.specifier.startsWith("@/")) {
        const suffix = imp.specifier.slice(2);
        for (const [fPath, fileComps] of compByFile.entries()) {
          const withoutExt = fPath.replace(/\.(tsx|jsx|ts|js)$/i, "");
          if (withoutExt.endsWith(`/${suffix}`) || withoutExt === `src/${suffix}` || withoutExt.endsWith(`/${suffix}/index`)) {
            resolvedCandidates.push(...fileComps);
          }
        }
      }

      for (const target of resolvedCandidates) {
        if (target.filePath === comp.filePath && target.name === comp.name) continue;
        if (!imp.importedNames.includes(target.name) && target.exportType !== "default") continue;

        const depType = comp.jsxUsages.includes(target.name) ? "renders" : "imports";
        const key = `${comp.filePath}:${comp.name}->${target.filePath}:${target.name}:${depType}`;
        if (edgeKeys.has(key)) continue;
        edgeKeys.add(key);

        dependencies.push({
          sourceName: comp.name,
          sourceFilePath: comp.filePath,
          targetName: target.name,
          targetFilePath: target.filePath,
          dependencyType: depType,
        });
      }
    }
  }

  return {
    framework,
    components,
    dependencies,
    designTokens,
  };
}

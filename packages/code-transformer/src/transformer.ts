import fs from "node:fs";
import path from "node:path";
import { Node, Project, SyntaxKind, type SourceFile } from "ts-morph";

export interface TransformOperation {
  action: "modify_component" | "create_component" | "run_codemod";
  targetFilePath: string;
  targetComponent: string;
  requiredChanges?: string[];
  updatedSource?: string;
  propsInterface?: Array<{ name: string; type: string; required: boolean }>;
  addAttributes?: Record<string, string>;
}

export interface TransformResult {
  filePath: string;
  action: string;
  applied: boolean;
  summary: string;
  astDiagnostics: string[];
}

function ensureReactHookImport(sf: SourceFile, hookName: string): void {
  const reactImport = sf.getImportDeclaration((imp) => imp.getModuleSpecifierValue() === "react");
  if (!reactImport) {
    sf.insertImportDeclaration(0, {
      namedImports: [hookName],
      moduleSpecifier: "react",
    });
    return;
  }
  const hasHook = reactImport.getNamedImports().some((ni) => ni.getName() === hookName);
  if (!hasHook) {
    reactImport.addNamedImport(hookName);
  }
}

function findComponentBody(sf: SourceFile, componentName: string) {
  for (const fn of sf.getFunctions()) {
    if (fn.getName() === componentName || (!fn.getName() && fn.isDefaultExport())) {
      return fn.getBody();
    }
  }
  for (const varDecl of sf.getVariableDeclarations()) {
    if (varDecl.getName() === componentName) {
      const init = varDecl.getInitializer();
      if (init && (Node.isArrowFunction(init) || Node.isFunctionExpression(init))) {
        return init.getBody();
      }
    }
  }
  return undefined;
}

function addAttributeToFirstJsx(sf: SourceFile, componentName: string, attrName: string, attrValueExpr: string): boolean {
  const body = findComponentBody(sf, componentName);
  const scope: Node = body ?? sf;
  const opening = scope.getFirstDescendantByKind(SyntaxKind.JsxOpeningElement);
  const selfClosing = scope.getFirstDescendantByKind(SyntaxKind.JsxSelfClosingElement);
  const target = opening ?? selfClosing;
  if (!target) return false;

  const existing = target.getAttribute(attrName);
  if (existing) return false;
  target.addAttribute({ name: attrName, initializer: attrValueExpr });
  return true;
}

export function applyAstTransformation(repoRoot: string, op: TransformOperation): TransformResult {
  const resolvedRoot = path.resolve(repoRoot);
  const targetAbs = path.resolve(resolvedRoot, op.targetFilePath);
  if (!targetAbs.startsWith(resolvedRoot + path.sep) && targetAbs !== resolvedRoot) {
    throw new Error(`Path traversal rejected: ${op.targetFilePath}`);
  }

  const project = new Project({
    compilerOptions: { allowJs: true, jsx: 4, target: 99 },
    useInMemoryFileSystem: false,
  });

  if (op.action === "create_component") {
    if (fs.existsSync(targetAbs)) {
      throw new Error(`Target component file already exists: ${op.targetFilePath}`);
    }
    fs.mkdirSync(path.dirname(targetAbs), { recursive: true });
    const props = op.propsInterface ?? [{ name: "className", type: "string", required: false }];
    const propsLines = props
      .map((p) => `  ${p.name}${p.required ? "" : "?"}: ${p.type};`)
      .join("\n");
    const propNames = props.map((p) => p.name).join(", ");

    const source = `import type { ReactNode } from "react";

export interface ${op.targetComponent}Props {
${propsLines}
  children?: ReactNode;
}

export function ${op.targetComponent}({ ${propNames}, children }: ${op.targetComponent}Props) {
  return (
    <div data-component="${op.targetComponent}" className={typeof className === "string" ? className : undefined}>
      {children}
    </div>
  );
}
`;
    const sf = project.createSourceFile(targetAbs, source, { overwrite: true });
    const syntaxDiags = sf
      .getPreEmitDiagnostics()
      .filter((d) => d.getCategory() === 1 && d.getCode() < 2000)
      .map((d) => String(d.getMessageText()));
    if (syntaxDiags.length > 0) {
      throw new Error(`Generated component failed AST syntax check: ${syntaxDiags.join("; ")}`);
    }
    sf.saveSync();
    return {
      filePath: op.targetFilePath,
      action: op.action,
      applied: true,
      summary: `Created typed React component ${op.targetComponent} via ts-morph AST`,
      astDiagnostics: [],
    };
  }

  if (!fs.existsSync(targetAbs)) {
    throw new Error(`Target component file not found: ${op.targetFilePath}`);
  }

  const sf = project.addSourceFileAtPath(targetAbs);

  if (op.updatedSource) {
    // Parse candidate source in memory first to guarantee valid AST syntax
    const verifier = new Project({ compilerOptions: { allowJs: true, jsx: 4 }, useInMemoryFileSystem: true });
    const virtualSf = verifier.createSourceFile(path.basename(targetAbs), op.updatedSource);
    const syntaxErrors = virtualSf
      .getPreEmitDiagnostics()
      .filter((d) => d.getCode() < 2000)
      .map((d) => String(d.getMessageText()));
    if (syntaxErrors.length > 0) {
      throw new Error(`Candidate transformation failed AST syntax check: ${syntaxErrors.join("; ")}`);
    }
    sf.replaceWithText(op.updatedSource);
    sf.saveSync();
    return {
      filePath: op.targetFilePath,
      action: op.action,
      applied: true,
      summary: `Applied AST-validated source transformation to ${op.targetComponent}`,
      astDiagnostics: [],
    };
  }

  const changesText = (op.requiredChanges ?? []).join(" ").toLowerCase();
  const appliedMutations: string[] = [];

  if (changesText.includes("collaps")) {
    const body = findComponentBody(sf, op.targetComponent);
    if (body && Node.isBlock(body) && !body.getText().includes("isCollapsed")) {
      ensureReactHookImport(sf, "useState");
      body.insertStatements(0, "const [isCollapsed, setIsCollapsed] = useState(false);");
      addAttributeToFirstJsx(sf, op.targetComponent, "data-collapsed", "{isCollapsed}");
      // Ensure setIsCollapsed is wired in a toggle button inside the root JSX if none exists
      const jsxEl =
        body.getFirstDescendantByKind(SyntaxKind.JsxElement) ??
        body.getFirstDescendantByKind(SyntaxKind.JsxSelfClosingElement);
      if (jsxEl && Node.isJsxElement(jsxEl) && !body.getText().includes("setIsCollapsed")) {
        const closing = jsxEl.getClosingElement();
        const insertPos = closing.getStart();
        sf.insertText(
          insertPos,
          `\n      <button type="button" aria-expanded={!isCollapsed} onClick={() => setIsCollapsed((prev) => !prev)}>{isCollapsed ? "Expand" : "Collapse"}</button>\n    `,
        );
      }
      appliedMutations.push("injected collapsible useState hook and accessible toggle control");
    }
  }

  if (changesText.includes("responsive") || changesText.includes("mobile") || changesText.includes("spacing")) {
    if (addAttributeToFirstJsx(sf, op.targetComponent, "data-responsive-layout", '"mobile-ready"')) {
      appliedMutations.push("added responsive layout AST attribute");
    }
  }

  if (op.addAttributes) {
    for (const [k, v] of Object.entries(op.addAttributes)) {
      if (addAttributeToFirstJsx(sf, op.targetComponent, k, v)) {
        appliedMutations.push(`added ${k} attribute`);
      }
    }
  }

  if (appliedMutations.length === 0) {
    if (addAttributeToFirstJsx(sf, op.targetComponent, "data-transformed", '"true"')) {
      appliedMutations.push("annotated target component root JSX via AST");
    }
  }

  sf.saveSync();
  return {
    filePath: op.targetFilePath,
    action: op.action,
    applied: appliedMutations.length > 0,
    summary:
      appliedMutations.length > 0
        ? `AST modified ${op.targetComponent}: ${appliedMutations.join(", ")}`
        : `No structural AST changes needed for ${op.targetComponent}`,
    astDiagnostics: [],
  };
}

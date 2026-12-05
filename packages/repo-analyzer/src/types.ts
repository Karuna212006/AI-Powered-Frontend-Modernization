export interface PropDefinition {
  name: string;
  type: string;
  required: boolean;
}

export interface DiscoveredComponent {
  name: string;
  filePath: string;
  framework: string;
  exportType: "named" | "default" | "both";
  category: "page" | "layout" | "reusable" | "component";
  propsTypeName: string | null;
  props: PropDefinition[];
  hooks: string[];
  imports: string[];
  styles: string[];
  jsxUsages: string[];
  testFiles: string[];
}

export interface ComponentDependencyEdge {
  sourceName: string;
  sourceFilePath: string;
  targetName: string;
  targetFilePath: string;
  dependencyType: "renders" | "imports";
}

export interface DesignTokenRecord {
  tokenName: string;
  category: string;
  value: string;
  sourcePath: string;
}

export interface FrameworkDetectionResult {
  adapter: string;
  framework: string;
  reactVersion: string | null;
  typescriptVersion: string | null;
  buildSystem: string | null;
  packageManager: string;
  cssFrameworks: string[];
  componentLibraries: string[];
  testingFrameworks: string[];
}

export interface RepositoryAnalysisReport {
  framework: FrameworkDetectionResult;
  components: DiscoveredComponent[];
  dependencies: ComponentDependencyEdge[];
  designTokens: DesignTokenRecord[];
}

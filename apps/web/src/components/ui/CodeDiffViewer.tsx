import { DiffEditor } from "@monaco-editor/react";

interface CodeDiffViewerProps {
  original: string;
  modified: string;
  filePath: string;
}

function inferLanguage(filePath: string): string {
  if (filePath.endsWith(".tsx") || filePath.endsWith(".ts")) return "typescript";
  if (filePath.endsWith(".jsx") || filePath.endsWith(".js")) return "javascript";
  if (filePath.endsWith(".css")) return "css";
  if (filePath.endsWith(".json")) return "json";
  return "plaintext";
}

export function CodeDiffViewer({ original, modified, filePath }: CodeDiffViewerProps) {
  const isJsdom = typeof navigator !== "undefined" && navigator.userAgent.toLowerCase().includes("jsdom");

  if (isJsdom) {
    return (
      <div className="grid gap-3 rounded-md border border-border bg-slate-950 p-3 font-mono text-xs text-slate-100 md:grid-cols-2">
        <div>
          <p className="mb-1 text-slate-400">Original ({filePath})</p>
          <pre className="overflow-auto">{original}</pre>
        </div>
        <div>
          <p className="mb-1 text-emerald-400">Modified ({filePath})</p>
          <pre className="overflow-auto">{modified}</pre>
        </div>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-md border border-border">
      <DiffEditor
        height="360px"
        language={inferLanguage(filePath)}
        original={original}
        modified={modified}
        theme="vs-dark"
        options={{
          readOnly: true,
          renderSideBySide: true,
          minimap: { enabled: false },
          scrollBeyondLastLine: false,
          fontSize: 12,
        }}
      />
    </div>
  );
}

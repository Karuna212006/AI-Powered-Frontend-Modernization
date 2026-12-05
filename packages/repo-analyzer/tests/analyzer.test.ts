import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { analyzeRepository } from "../src/reactAstAnalyzer.js";

describe("ReactTypeScriptViteAdapter AST analyzer", () => {
  it("detects framework, components, props, hooks, styles, tests, tokens, and dependency edges", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "eftp-analyzer-"));
    try {
      fs.writeFileSync(
        path.join(tmp, "package.json"),
        JSON.stringify({
          name: "sample-vite-app",
          dependencies: { react: "^18.3.1", "lucide-react": "^0.460.0" },
          devDependencies: { typescript: "^5.6.3", vite: "^5.4.0", tailwindcss: "^3.4.0", vitest: "^2.1.5" },
        }),
      );
      fs.mkdirSync(path.join(tmp, "src", "components"), { recursive: true });
      fs.mkdirSync(path.join(tmp, "src", "pages"), { recursive: true });
      fs.writeFileSync(
        path.join(tmp, "src", "index.css"),
        ":root { --color-brand: #1d4ed8; --space-md: 16px; }\n",
      );
      fs.writeFileSync(
        path.join(tmp, "src", "components", "Sidebar.tsx"),
        `import { useState } from "react";
import "../index.css";

export interface SidebarProps {
  title: string;
  collapsed?: boolean;
}

export const Sidebar = ({ title, collapsed = false }: SidebarProps) => {
  const [open, setOpen] = useState(!collapsed);
  return <aside data-open={open}>{title}</aside>;
};
`,
      );
      fs.writeFileSync(
        path.join(tmp, "src", "components", "Badge.tsx"),
        `import React from "react";

type BadgeProps = { label: string; };

const Badge: React.FC<BadgeProps> = ({ label }) => <span>{label}</span>;
export default Badge;
`,
      );
      fs.writeFileSync(
        path.join(tmp, "src", "pages", "DashboardPage.tsx"),
        `import { Sidebar } from "../components/Sidebar";
import Badge from "../components/Badge";

export default function DashboardPage() {
  return (
    <main>
      <Sidebar title="Main" />
      <Badge label="Live" />
    </main>
  );
}
`,
      );
      fs.writeFileSync(
        path.join(tmp, "src", "components", "Sidebar.test.tsx"),
        `import { Sidebar } from "./Sidebar";\nconsole.log(Sidebar);\n`,
      );

      const report = analyzeRepository(tmp);

      expect(report.framework.framework).toBe("react");
      expect(report.framework.buildSystem).toContain("vite");
      expect(report.framework.cssFrameworks).toContain("tailwindcss");
      expect(report.framework.testingFrameworks).toContain("vitest");

      const sidebar = report.components.find((c) => c.name === "Sidebar");
      expect(sidebar).toBeDefined();
      expect(sidebar?.exportType).toBe("named");
      expect(sidebar?.hooks).toContain("useState");
      expect(sidebar?.props).toEqual([
        { name: "title", type: "string", required: true },
        { name: "collapsed", type: "boolean", required: false },
      ]);
      expect(sidebar?.testFiles).toContain("src/components/Sidebar.test.tsx");

      const badge = report.components.find((c) => c.name === "Badge");
      expect(badge).toBeDefined();
      expect(badge?.exportType).toBe("default");
      expect(badge?.props).toEqual([{ name: "label", type: "string", required: true }]);

      const page = report.components.find((c) => c.name === "DashboardPage");
      expect(page).toBeDefined();
      expect(page?.category).toBe("page");
      expect(page?.exportType).toBe("default");

      expect(report.dependencies).toContainEqual({
        sourceName: "DashboardPage",
        sourceFilePath: "src/pages/DashboardPage.tsx",
        targetName: "Sidebar",
        targetFilePath: "src/components/Sidebar.tsx",
        dependencyType: "renders",
      });
      expect(report.dependencies).toContainEqual({
        sourceName: "DashboardPage",
        sourceFilePath: "src/pages/DashboardPage.tsx",
        targetName: "Badge",
        targetFilePath: "src/components/Badge.tsx",
        dependencyType: "renders",
      });

      expect(report.designTokens.length).toBe(2);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});

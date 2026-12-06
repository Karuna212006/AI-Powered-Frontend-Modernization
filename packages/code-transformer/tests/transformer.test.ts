import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { applyAstTransformation } from "../src/transformer.js";

describe("ts-morph AST code transformer", () => {
  it("modifies an existing React component with collapsible state and responsive attributes while preserving props", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "eftp-transform-"));
    try {
      const compPath = path.join(tmp, "src", "components", "Sidebar.tsx");
      fs.mkdirSync(path.dirname(compPath), { recursive: true });
      fs.writeFileSync(
        compPath,
        `export interface SidebarProps { title: string; }

export function Sidebar({ title }: SidebarProps) {
  return (
    <aside aria-label="Primary">
      <span>{title}</span>
    </aside>
  );
}
`,
      );

      const res = applyAstTransformation(tmp, {
        action: "modify_component",
        targetFilePath: "src/components/Sidebar.tsx",
        targetComponent: "Sidebar",
        requiredChanges: ["Make sidebar collapsible", "Support mobile responsiveness"],
      });

      expect(res.applied).toBe(true);
      const updated = fs.readFileSync(compPath, "utf-8");
      expect(updated).toContain('import { useState } from "react";');
      expect(updated).toContain("const [isCollapsed, setIsCollapsed] = useState(false);");
      expect(updated).toContain("data-collapsed={isCollapsed}");
      expect(updated).toContain('data-responsive-layout="mobile-ready"');
      expect(updated).toContain("export interface SidebarProps");
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });

  it("creates a new typed React component and blocks path traversal", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "eftp-transform-create-"));
    try {
      const created = applyAstTransformation(tmp, {
        action: "create_component",
        targetFilePath: "src/components/MobileDrawer.tsx",
        targetComponent: "MobileDrawer",
        propsInterface: [{ name: "open", type: "boolean", required: true }],
      });
      expect(created.applied).toBe(true);
      const content = fs.readFileSync(path.join(tmp, "src", "components", "MobileDrawer.tsx"), "utf-8");
      expect(content).toContain("export interface MobileDrawerProps");
      expect(content).toContain("open: boolean;");

      expect(() =>
        applyAstTransformation(tmp, {
          action: "modify_component",
          targetFilePath: "../../outside.tsx",
          targetComponent: "Outside",
        }),
      ).toThrow(/Path traversal rejected/i);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  });
});

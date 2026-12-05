import fs from "node:fs";
import path from "node:path";
import type { DesignTokenRecord } from "./types.js";

const IGNORED_DIRS = new Set(["node_modules", ".git", "dist", "build", ".venv"]);

function walkCssFiles(dir: string, root: string, acc: string[] = []): string[] {
  if (!fs.existsSync(dir)) return acc;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (IGNORED_DIRS.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkCssFiles(full, root, acc);
    } else if (entry.isFile() && /\.(css|scss)$/i.test(entry.name)) {
      acc.push(full);
    }
  }
  return acc;
}

function classifyToken(name: string, value: string): string {
  const lower = name.toLowerCase();
  if (lower.includes("color") || lower.includes("bg") || lower.includes("ink") || /^#[0-9a-f]{3,8}$/i.test(value) || value.startsWith("rgb") || value.startsWith("hsl")) {
    return "color";
  }
  if (lower.includes("font") || lower.includes("text")) return "typography";
  if (lower.includes("space") || lower.includes("gap") || lower.includes("padding") || lower.includes("margin")) {
    return "spacing";
  }
  if (lower.includes("radius")) return "radius";
  return "other";
}

export function extractDesignTokens(repoRoot: string): DesignTokenRecord[] {
  const tokens: DesignTokenRecord[] = [];
  const seen = new Set<string>();
  const cssFiles = walkCssFiles(repoRoot, repoRoot);

  const varRegex = /(--[a-zA-Z0-9_-]+)\s*:\s*([^;{}]+);/g;
  for (const file of cssFiles) {
    const relPath = path.relative(repoRoot, file).replace(/\\/g, "/");
    const content = fs.readFileSync(file, "utf-8");
    let match: RegExpExecArray | null;
    while ((match = varRegex.exec(content)) !== null) {
      const tokenName = match[1].trim();
      const value = match[2].trim();
      const key = `${relPath}:${tokenName}`;
      if (seen.has(key)) continue;
      seen.add(key);
      tokens.push({
        tokenName,
        category: classifyToken(tokenName, value),
        value,
        sourcePath: relPath,
      });
    }
  }
  return tokens;
}

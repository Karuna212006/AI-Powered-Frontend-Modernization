import fs from "node:fs";
import path from "node:path";
import type { FrameworkDetectionResult } from "./types.js";

function readPackageJson(repoRoot: string): Record<string, unknown> | null {
  const pkgPath = path.join(repoRoot, "package.json");
  if (!fs.existsSync(pkgPath)) return null;
  try {
    return JSON.parse(fs.readFileSync(pkgPath, "utf-8")) as Record<string, unknown>;
  } catch {
    return null;
  }
}

export function detectFramework(repoRoot: string): FrameworkDetectionResult {
  const pkg = readPackageJson(repoRoot);
  const deps = {
    ...((pkg?.dependencies as Record<string, string> | undefined) ?? {}),
    ...((pkg?.devDependencies as Record<string, string> | undefined) ?? {}),
  };

  let packageManager = "npm";
  if (fs.existsSync(path.join(repoRoot, "pnpm-lock.yaml"))) packageManager = "pnpm";
  else if (fs.existsSync(path.join(repoRoot, "yarn.lock"))) packageManager = "yarn";
  else if (fs.existsSync(path.join(repoRoot, "bun.lockb")) || fs.existsSync(path.join(repoRoot, "bun.lock"))) {
    packageManager = "bun";
  }

  let buildSystem: string | null = null;
  if (deps.vite || fs.existsSync(path.join(repoRoot, "vite.config.ts")) || fs.existsSync(path.join(repoRoot, "vite.config.js"))) {
    buildSystem = deps.vite ? `vite (${deps.vite})` : "vite";
  } else if (deps.next) {
    buildSystem = `next (${deps.next})`;
  } else if (deps["react-scripts"]) {
    buildSystem = `create-react-app (${deps["react-scripts"]})`;
  } else if (deps.webpack) {
    buildSystem = `webpack (${deps.webpack})`;
  }

  const cssFrameworks: string[] = [];
  if (deps.tailwindcss) cssFrameworks.push("tailwindcss");
  if (deps["styled-components"]) cssFrameworks.push("styled-components");
  if (deps["@emotion/react"]) cssFrameworks.push("emotion");
  if (deps.sass || deps["sass-embedded"]) cssFrameworks.push("sass");

  const componentLibraries: string[] = [];
  if (Object.keys(deps).some((k) => k.startsWith("@radix-ui/"))) componentLibraries.push("radix-ui");
  if (deps["lucide-react"]) componentLibraries.push("lucide-react");
  if (deps["@mui/material"]) componentLibraries.push("mui");
  if (deps.antd) componentLibraries.push("antd");
  if (deps["@chakra-ui/react"]) componentLibraries.push("chakra-ui");
  if (fs.existsSync(path.join(repoRoot, "components.json"))) componentLibraries.push("shadcn/ui");

  const testingFrameworks: string[] = [];
  if (deps.vitest) testingFrameworks.push("vitest");
  if (deps.jest) testingFrameworks.push("jest");
  if (deps["@testing-library/react"]) testingFrameworks.push("react-testing-library");
  if (deps.playwright || deps["@playwright/test"]) testingFrameworks.push("playwright");
  if (Object.keys(deps).some((k) => k.startsWith("@storybook/"))) testingFrameworks.push("storybook");

  const framework = deps.next ? "nextjs" : deps.react ? "react" : deps.vue ? "vue" : "unknown";

  return {
    adapter: "ReactTypeScriptViteAdapter",
    framework,
    reactVersion: deps.react ?? null,
    typescriptVersion: deps.typescript ?? null,
    buildSystem,
    packageManager,
    cssFrameworks,
    componentLibraries,
    testingFrameworks,
  };
}

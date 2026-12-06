import fs from "node:fs";
import { applyAstTransformation, type TransformOperation } from "./transformer.js";

const repoRoot = process.argv[2];
const specPath = process.argv[3];

if (!repoRoot || !specPath) {
  console.error("Usage: node dist/cli.js <repo-root> <operations-json-path>");
  process.exit(1);
}

const operations = JSON.parse(fs.readFileSync(specPath, "utf-8")) as TransformOperation[];
const results = operations.map((op) => applyAstTransformation(repoRoot, op));
process.stdout.write(JSON.stringify({ results }));

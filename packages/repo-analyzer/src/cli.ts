import { analyzeRepository } from "./reactAstAnalyzer.js";

const targetPath = process.argv[2];
if (!targetPath) {
  console.error("Usage: node dist/cli.js <repository-path>");
  process.exit(1);
}

const report = analyzeRepository(targetPath);
process.stdout.write(JSON.stringify(report));

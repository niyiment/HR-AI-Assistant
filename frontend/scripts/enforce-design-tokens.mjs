/**
 * Design Token Enforcement Linter (Technical Spec Section 19.5)
 *
 * Scans `src/components`, `src/features`, `src/app`, and `src/design-system/primitives`
 * and fails CI if any component hardcodes raw hex colors (`#...`), `rgb(...)`/`hsl(...)`,
 * or inline pixel spacing/radius literals (`padding: 12px`, `borderRadius: "8px"`, etc.)
 * instead of consuming `--token-*` variables from `src/design-system/tokens/`.
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const SRC_ROOT = path.resolve(__dirname, "../src");
const ALLOWED_TOKEN_DIRS = new Set([
  path.resolve(SRC_ROOT, "design-system/tokens"),
  path.resolve(SRC_ROOT, "design-system/themes"),
]);

const FORBIDDEN_PATTERNS = [
  {
    name: "Hardcoded hex color literal",
    regex: /#[0-9a-fA-F]{3,8}\b/g,
  },
  {
    name: "Hardcoded rgb/rgba/hsl color function",
    regex: /\b(?:rgba?|hsla?)\s*\(/g,
  },
  {
    name: "Hardcoded pixel spacing/radius style literal",
    regex: /\b(?:padding|margin|gap|borderRadius|border-radius)\s*:\s*["']?\d+px\b/g,
  },
];

function isInsideAllowedTokenDir(filePath) {
  const resolved = path.resolve(filePath);
  for (const dir of ALLOWED_TOKEN_DIRS) {
    if (resolved.startsWith(dir)) return true;
  }
  return false;
}

function walkFiles(dir, collected = []) {
  if (!fs.existsSync(dir)) return collected;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      walkFiles(full, collected);
    } else if (/\.(tsx?|css)$/.test(entry.name)) {
      collected.push(full);
    }
  }
  return collected;
}

const files = walkFiles(SRC_ROOT);
const violations = [];

for (const file of files) {
  if (isInsideAllowedTokenDir(file)) continue;
  const content = fs.readFileSync(file, "utf8");
  const lines = content.split(/\r?\n/);
  lines.forEach((line, idx) => {
    for (const rule of FORBIDDEN_PATTERNS) {
      rule.regex.lastIndex = 0;
      const match = rule.regex.exec(line);
      if (match) {
        violations.push(
          `${path.relative(SRC_ROOT, file)}:${idx + 1} — ${rule.name} ("${match[0]}"). Consume CSS design tokens instead.`
        );
      }
    }
  });
}

if (violations.length > 0) {
  console.error("Design Token Lint Failed (Section 19.5):");
  for (const v of violations) console.error(`  - ${v}`);
  process.exit(1);
}

console.log(`Design Token Lint Passed across ${files.length} source files.`);

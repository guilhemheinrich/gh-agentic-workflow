#!/usr/bin/env node
// Prints a markdown job summary for a build output directory.
//
//   node scripts/agensi-pack/summary.mjs [outDir]    (default: dist-agensi)
//
// Reads <out>/manifest.json and <out>/<id>/report.json; tolerates missing files.

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const readJson = (file) => {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
};
const cell = (s) => String(s ?? '').replace(/\|/g, '\|').replace(/\r?\n/g, ' ');
const code = (s) => `\`${String(s).replace(/`/g, "'")}\``;

export function renderSummary(out) {
  const lines = ['### Agensi packages', ''];
  const manifest = readJson(path.join(out, 'manifest.json'));
  const packages = Array.isArray(manifest?.packages) ? manifest.packages : [];
  if (!packages.length) {
    lines.push('No manifest produced.');
    return `${lines.join('\n')}\n`;
  }
  lines.push('| Package | Version | Status | Errors | Warnings |', '|---|---|---|---|---|');
  const reports = new Map();
  for (const p of packages) {
    const report = readJson(path.join(out, String(p.id), 'report.json'));
    reports.set(p.id, report);
    const errors = report?.errors?.length ?? p.errors ?? 0;
    const warnings = report?.warnings?.length ?? p.warnings ?? 0;
    lines.push(`| ${cell(p.id)} | ${cell(p.version)} | ${cell(p.status)} | ${errors} | ${warnings} |`);
  }
  for (const p of packages) {
    const report = reports.get(p.id);
    const findings = [
      ...(report?.errors ?? []).map((f) => ({ ...f, level: 'error' })),
      ...(report?.warnings ?? []).map((f) => ({ ...f, level: 'warning' })),
    ];
    if (!findings.length) continue;
    lines.push('', `#### ${p.id}`, '');
    for (const f of findings) {
      const file = [f.skill, f.file].filter(Boolean).join('/');
      lines.push(`- **${f.level}** ${code(f.rule)}${file ? ` ${code(file)}` : ''}: ${String(f.message).replace(/\r?\n/g, ' ')}`);
    }
  }
  return `${lines.join('\n')}\n`;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.stdout.write(renderSummary(path.resolve(process.argv[2] ?? 'dist-agensi')));
}

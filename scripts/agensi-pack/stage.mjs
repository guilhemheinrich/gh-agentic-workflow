// Staging: copies a skill folder to a temporary directory, applies the
// configured adaptations and rewrites the SKILL.md frontmatter. The source
// tree is only ever read.

import fs from 'node:fs';
import path from 'node:path';
import { globSync } from 'glob';
import { classify } from './lint.mjs';

// Ignored silently: local clutter that is never committed.
const JUNK = (name) => name === '.DS_Store' || name === '__pycache__' || name.endsWith('.pyc');

/** Sorted posix paths of all files under `dir` (junk skipped, symlinks refused). */
export function walkFiles(dir) {
  const out = [];
  const rec = (rel) => {
    const entries = fs.readdirSync(path.join(dir, rel), { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1));
    for (const e of entries) {
      if (JUNK(e.name)) continue;
      const r = rel ? `${rel}/${e.name}` : e.name;
      if (e.isSymbolicLink()) throw new Error(`symlink not supported: ${path.join(dir, r)}`);
      if (e.isDirectory()) rec(r);
      else out.push(r);
    }
  };
  rec('');
  return out;
}

/** Reads a directory into Map<relPath, Buffer>. */
export function readTree(dir) {
  return new Map(walkFiles(dir).map((f) => [f, fs.readFileSync(path.join(dir, f))]));
}

/** Sets `name` and `version` in the frontmatter block of a SKILL.md, touching nothing else. */
export function rewriteFrontmatter(text, { name, version }) {
  const m = /^---(\r?\n)([\s\S]*?)(\r?\n)---(\r?\n|$)/.exec(text);
  if (!m) return { text, changed: false, previousName: undefined };
  const nl = m[1];
  let block = m[2];
  const prev = /^name:[ \t]*(.*?)[ \t]*$/m.exec(block);
  const previousName = prev ? prev[1].replace(/^["']|["']$/g, '') : undefined;
  const nameLine = `name: ${name}`;
  const versionLine = `version: "${version}"`;
  block = prev ? block.replace(/^name:.*$/m, nameLine) : `${nameLine}${nl}${block}`;
  block = /^version:.*$/m.test(block) ? block.replace(/^version:.*$/m, versionLine) : `${block}${nl}${versionLine}`;
  const next = `---${nl}${block}${m[3]}---${m[4]}${text.slice(m[0].length)}`;
  return { text: next, changed: next !== text, previousName };
}

const toLf = (buf) => Buffer.from(buf.toString('utf8').replace(/\r\n/g, '\n'), 'utf8');

/**
 * Copies skills/<name> into destDir.
 * @returns {{notes: {rule: string, message: string}[]}}
 */
export function stageSkill({ root, name, destDir, version, adaptation = {} }) {
  const src = path.join(root, 'skills', name);
  if (!fs.existsSync(path.join(src))) throw new Error(`skill folder not found: skills/${name}`);
  const notes = [];

  const excluded = new Set(
    adaptation.exclude?.length ? globSync(adaptation.exclude, { cwd: src, dot: true, nodir: true, posix: true }) : [],
  );
  if (excluded.has('SKILL.md')) throw new Error(`adaptations.${name}.exclude must not remove SKILL.md`);

  const files = new Map();
  for (const rel of walkFiles(src)) {
    if (excluded.has(rel)) continue;
    files.set(rel, fs.readFileSync(path.join(src, rel)));
  }
  if (adaptation.overlay) {
    const overlayDir = path.join(root, adaptation.overlay);
    if (!fs.existsSync(overlayDir)) throw new Error(`overlay directory not found: ${adaptation.overlay}`);
    for (const rel of walkFiles(overlayDir)) files.set(rel, fs.readFileSync(path.join(overlayDir, rel)));
  }

  for (const [rel, buf] of files) {
    let data = classify(rel, buf) === 'text' ? toLf(buf) : buf;
    if (rel === 'SKILL.md') {
      const r = rewriteFrontmatter(data.toString('utf8'), { name, version });
      if (r.previousName !== undefined && r.previousName !== name) {
        notes.push({ rule: 'frontmatter-name-rewritten', message: `SKILL.md name "${r.previousName}" rewritten to "${name}"` });
      }
      data = Buffer.from(r.text, 'utf8');
    }
    const dest = path.join(destDir, rel);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, data);
  }
  return { notes };
}

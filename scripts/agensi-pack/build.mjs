#!/usr/bin/env node
// Packages repo skills into ZIPs for manual upload to the Agensi marketplace.
//
//   node scripts/agensi-pack/build.mjs [--out dist-agensi] [--version X.Y.Z] [--only id]
//
// Output per enabled package, in <out>/<id>/: <id>.zip, listing.md,
// submit.json, report.json; plus <out>/manifest.json. Exit code 1 when the
// configuration or any lint rule reports an error.

import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import yaml from 'js-yaml';
import { loadPackagesConfig, loadPrivatePlugins, loadRegistry, validatePackages } from './config.mjs';
import { annotationLines } from './annotations.mjs';
import { lintArchive, lintListing, lintSkill } from './lint.mjs';
import { readTree, stageSkill } from './stage.mjs';
import { createZip, readZip } from './zip.mjs';

const DEFAULT_VERSION = '1.0.0';
const VERSION_RE = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;

const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const json = (v) => `${JSON.stringify(v, null, 2)}\n`;
const clean = (s) => String(s).trim().replace(/\s+/g, ' ');

export function renderListing(listing, { version, skills, kind }) {
  const lines = [
    `# ${clean(listing.title)}`,
    '',
    `**Summary:** ${clean(listing.summary)}`,
    '',
    `- Category: ${listing.category}`,
    `- Tags: ${listing.tags.join(', ')}`,
    `- Price: ${listing.price === 0 ? 'Free' : listing.price}`,
    `- License: ${listing.license}`,
    `- Version: ${version}`,
    `- Type: ${kind === 'pack' ? `pack of ${skills.length} skills` : 'single skill'}`,
    '',
    '## Features',
    '',
    ...listing.features.map((f) => `- ${clean(f)}`),
  ];
  if (kind === 'pack') lines.push('', '## Included skills', '', ...skills.map((s) => `- ${s}`));
  return `${lines.join('\n')}\n`;
}

function packReadme(listing, skills) {
  return [
    `# ${clean(listing.title)}`,
    '',
    clean(listing.summary),
    '',
    '## Features',
    '',
    ...listing.features.map((f) => `- ${clean(f)}`),
    '',
    '## Included skills',
    '',
    ...skills.map((s) => `- skills/${s}/SKILL.md`),
    '',
  ].join('\n');
}

function buildOne(pkg, { root, version: cliVersion }) {
  const findings = [];
  const listingFile = path.join(root, pkg.listing);
  let listing = null;
  if (!fs.existsSync(listingFile)) {
    findings.push({ level: 'error', rule: 'listing-missing', message: `listing file not found: ${pkg.listing}` });
  } else {
    listing = yaml.load(fs.readFileSync(listingFile, 'utf8'));
    findings.push(...lintListing(listing, pkg.listing));
  }
  const version = cliVersion ?? listing?.version ?? DEFAULT_VERSION;
  if (!VERSION_RE.test(String(version))) {
    findings.push({ level: 'error', rule: 'version', message: `invalid version "${version}" (expected X.Y.Z)` });
  }

  const entries = [];
  const staging = fs.mkdtempSync(path.join(os.tmpdir(), 'agensi-stage-'));
  try {
    for (const name of pkg.skills) {
      const dir = path.join(staging, name);
      let notes = [];
      try {
        ({ notes } = stageSkill({ root, name, destDir: dir, version: String(version), adaptation: pkg.adaptations[name] }));
      } catch (e) {
        findings.push({ level: 'error', rule: 'stage', skill: name, message: e.message });
        continue;
      }
      for (const n of notes) findings.push({ level: 'warning', skill: name, ...n });
      const files = readTree(dir);
      findings.push(...lintSkill({ name, files, allowSecretPaths: pkg.adaptations[name]?.allowSecretPaths }));
      const prefix = pkg.kind === 'pack' ? `skills/${name}/` : `${name}/`;
      for (const [rel, data] of files) entries.push({ name: prefix + rel, data });
    }
  } finally {
    fs.rmSync(staging, { recursive: true, force: true });
  }
  if (pkg.kind === 'pack' && listing && typeof listing.title === 'string') {
    entries.push({ name: 'README.md', data: Buffer.from(packReadme(listing, pkg.skills), 'utf8') });
    const shared = path.join(root, 'skills', 'shared');
    if (fs.existsSync(shared)) {
      for (const [rel, data] of readTree(shared)) entries.push({ name: `shared/${rel}`, data });
    }
  }

  const hasErrors = () => findings.some((f) => f.level === 'error');
  let zip = null;
  if (!hasErrors()) {
    zip = createZip(entries);
    findings.push(...lintArchive({ fileCount: entries.length, zipBytes: zip.length }));
    const back = readZip(zip);
    if (back.length !== entries.length) findings.push({ level: 'error', rule: 'zip-verify', message: 'zip read-back mismatch' });
  }
  return { pkg, listing, version: String(version), findings, entries, zip: hasErrors() ? null : zip };
}

/**
 * @returns {{ok: boolean, configErrors: string[], results: object[], skipped: string[], manifest: object|null}}
 */
export function buildPackages({ root, out, version, only, packagesFile } = {}) {
  const raw = loadPackagesConfig(root, packagesFile);
  const { packages, skipped, errors } = validatePackages(raw, {
    registry: loadRegistry(root),
    privatePlugins: loadPrivatePlugins(root),
  });
  if (errors.length) return { ok: false, configErrors: errors, results: [], skipped, manifest: null };
  if (only && !packages.some((p) => p.id === only)) {
    const why = skipped.includes(only) ? 'is disabled' : 'is not defined';
    return { ok: false, configErrors: [`--only ${only}: package ${why}`], results: [], skipped, manifest: null };
  }

  fs.mkdirSync(out, { recursive: true });
  const results = [];
  for (const pkg of packages.filter((p) => !only || p.id === only)) {
    const r = buildOne(pkg, { root, version });
    const dir = path.join(out, pkg.id);
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    const errorsFound = r.findings.filter((f) => f.level === 'error');
    const warnings = r.findings.filter((f) => f.level === 'warning');
    fs.writeFileSync(path.join(dir, 'report.json'), json({ id: pkg.id, version: r.version, errors: errorsFound, warnings }));
    const summary = { id: pkg.id, kind: pkg.kind, version: r.version, status: errorsFound.length ? 'failed' : 'ok', errors: errorsFound.length, warnings: warnings.length };
    if (r.zip) {
      const zipName = `${pkg.id}.zip`;
      const digest = sha256(r.zip);
      fs.writeFileSync(path.join(dir, zipName), r.zip);
      fs.writeFileSync(path.join(dir, 'listing.md'), renderListing(r.listing, { version: r.version, skills: pkg.skills, kind: pkg.kind }));
      const l = r.listing;
      fs.writeFileSync(
        path.join(dir, 'submit.json'),
        json({
          title: clean(l.title),
          summary: clean(l.summary),
          category: l.category,
          tags: l.tags,
          features: l.features.map(clean),
          price: l.price,
          license: l.license,
          version: r.version,
          zip: zipName,
          sha256: digest,
          fileCount: r.entries.length,
          sizeBytes: r.zip.length,
        }),
      );
      Object.assign(summary, { zip: `${pkg.id}/${zipName}`, sha256: digest, fileCount: r.entries.length, sizeBytes: r.zip.length });
    }
    results.push({ ...summary, findings: r.findings });
  }
  const manifest = { packages: results.map(({ findings, ...s }) => s) };
  fs.writeFileSync(path.join(out, 'manifest.json'), json(manifest));
  return { ok: results.every((r) => r.status === 'ok'), configErrors: [], results, skipped, manifest };
}

function parseArgs(argv) {
  const o = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--out') o.out = argv[++i];
    else if (a === '--version') o.version = argv[++i];
    else if (a === '--only') o.only = argv[++i];
    else if (a === '-h' || a === '--help') o.help = true;
    else throw new Error(`unknown argument: ${a}`);
  }
  return o;
}

function main() {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
  let args;
  try {
    args = parseArgs(process.argv.slice(2));
  } catch (e) {
    console.error(e.message);
    process.exit(2);
  }
  if (args.help) {
    console.log('usage: node scripts/agensi-pack/build.mjs [--out dist-agensi] [--version X.Y.Z] [--only id]');
    return;
  }
  const out = path.resolve(args.out ?? path.join(root, 'dist-agensi'));
  const res = buildPackages({ root, out, version: args.version, only: args.only });
  if (res.configErrors.length) {
    console.error('Configuration errors:');
    for (const e of res.configErrors) console.error(`  - ${e}`);
    process.exit(1);
  }
  for (const r of res.results) {
    console.log(`\n${r.status === 'ok' ? 'OK    ' : 'FAILED'} ${r.id} v${r.version} (${r.kind})`);
    if (r.zip) console.log(`  ${r.zip}  ${r.fileCount} files  ${r.sizeBytes} bytes  sha256 ${r.sha256}`);
    for (const f of r.findings) {
      const where = [f.skill, f.file].filter(Boolean).join('/');
      console.log(`  ${f.level === 'error' ? 'error  ' : 'warning'} [${f.rule}] ${where ? `${where}: ` : ''}${f.message}`);
    }
  }
  // GitHub Actions workflow commands (no-op outside Actions): surface findings as annotations.
  for (const r of res.results) for (const line of annotationLines(r.findings)) console.log(line);
  if (res.skipped.length) console.log(`\nSkipped (disabled): ${res.skipped.join(', ')}`);
  console.log(`\nOutput: ${out}`);
  if (!res.ok) process.exit(1);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();

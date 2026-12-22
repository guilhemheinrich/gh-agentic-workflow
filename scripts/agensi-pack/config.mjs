// Loading and validation of agensi/packages.yml against the asset registry.
// Every guardrail is a hard error; disabled packages are skipped silently.

import fs from 'node:fs';
import path from 'node:path';
import yaml from 'js-yaml';

export const PACKAGES_FILE = 'agensi/packages.yml';
export const PLUGIN_CONFIG_FILE = 'scripts/plugin-builder/config.json';
export const PACK_MIN = 2;
export const PACK_MAX = 50;

const ID_RE = /^[a-z0-9][a-z0-9-]*$/;
const ADAPTATION_KEYS = new Set(['exclude', 'overlay', 'allowSecretPaths']);

export function loadPackagesConfig(root, file = PACKAGES_FILE) {
  return yaml.load(fs.readFileSync(path.join(root, file), 'utf8'));
}

export function loadRegistry(root) {
  return yaml.load(fs.readFileSync(path.join(root, 'asset-registry.yml'), 'utf8'));
}

/** privatePlugins of the plugin builder; empty when that config is absent. */
export function loadPrivatePlugins(root) {
  const file = path.join(root, PLUGIN_CONFIG_FILE);
  if (!fs.existsSync(file)) return [];
  return JSON.parse(fs.readFileSync(file, 'utf8')).publication?.privatePlugins ?? [];
}

/** Map skill name -> registry entry, for entries of type skill living at skills/<name>/. */
export function skillIndex(registry) {
  const index = new Map();
  for (const entry of registry?.assets ?? []) {
    if (entry.type !== 'skill' || typeof entry.path !== 'string') continue;
    const p = entry.path.replace(/\/SKILL\.md$/, '').replace(/\/$/, '');
    const m = /^skills\/([^/]+)$/.exec(p);
    if (m) index.set(m[1], entry);
  }
  return index;
}

const asArray = (v) => (Array.isArray(v) ? v : v == null ? [] : [v]);
const isStringArray = (v) => Array.isArray(v) && v.every((x) => typeof x === 'string' && x.length > 0);

/**
 * @returns {{packages: object[], skipped: string[], errors: string[]}}
 * packages: enabled, validated packages (with `adaptations` resolved per skill).
 */
export function validatePackages(raw, { registry, privatePlugins = [] }) {
  const errors = [];
  const packages = [];
  const skipped = [];
  if (!raw || !Array.isArray(raw.packages)) {
    return { packages, skipped, errors: ['packages.yml: `packages` must be a list'] };
  }
  const adaptations = raw.adaptations ?? {};
  if (typeof adaptations !== 'object' || Array.isArray(adaptations)) {
    errors.push('packages.yml: `adaptations` must be a mapping');
  } else {
    for (const [skill, a] of Object.entries(adaptations)) {
      if (!a || typeof a !== 'object') {
        errors.push(`adaptations.${skill}: must be a mapping`);
        continue;
      }
      for (const k of Object.keys(a)) if (!ADAPTATION_KEYS.has(k)) errors.push(`adaptations.${skill}: unknown key "${k}"`);
      for (const k of ['exclude', 'allowSecretPaths']) {
        if (a[k] !== undefined && !isStringArray(a[k])) errors.push(`adaptations.${skill}.${k}: must be a list of strings`);
      }
      if (a.overlay !== undefined && typeof a.overlay !== 'string') errors.push(`adaptations.${skill}.overlay: must be a string`);
    }
  }

  const index = skillIndex(registry);
  const privateSet = new Set(privatePlugins);
  const seen = new Set();

  for (const [i, p] of raw.packages.entries()) {
    const where = `packages[${i}]${p?.id ? ` (${p.id})` : ''}`;
    if (!p || typeof p !== 'object') {
      errors.push(`${where}: must be a mapping`);
      continue;
    }
    if (typeof p.id !== 'string' || !ID_RE.test(p.id)) {
      errors.push(`${where}: id must match ${ID_RE}`);
      continue;
    }
    if (seen.has(p.id)) {
      errors.push(`${where}: duplicate package id "${p.id}"`);
      continue;
    }
    seen.add(p.id);
    if (p.enabled === false) {
      skipped.push(p.id);
      continue;
    }
    const before = errors.length;
    if (p.kind !== 'skill' && p.kind !== 'pack') errors.push(`${where}: kind must be "skill" or "pack"`);
    if (typeof p.listing !== 'string' || !p.listing || path.isAbsolute(p.listing) || p.listing.split(/[\\/]/).includes('..')) {
      errors.push(`${where}: listing must be a path inside the repository`);
    }
    if (!isStringArray(p.skills)) {
      errors.push(`${where}: skills must be a non-empty list of names`);
    } else {
      if (new Set(p.skills).size !== p.skills.length) errors.push(`${where}: duplicate skill in skills`);
      if (p.kind === 'skill' && p.skills.length !== 1) errors.push(`${where}: kind skill needs exactly 1 skill, got ${p.skills.length}`);
      if (p.kind === 'pack' && (p.skills.length < PACK_MIN || p.skills.length > PACK_MAX)) {
        errors.push(`${where}: kind pack needs ${PACK_MIN}..${PACK_MAX} skills, got ${p.skills.length}`);
      }
      for (const name of p.skills) {
        const entry = index.get(name);
        if (!entry) {
          errors.push(`${where}: skill "${name}" is not a skill asset of asset-registry.yml (expected path skills/${name}/)`);
          continue;
        }
        for (const plugin of asArray(entry.plugin)) {
          if (privateSet.has(plugin)) errors.push(`${where}: skill "${name}" belongs to private plugin "${plugin}" and cannot be published`);
        }
      }
    }
    if (errors.length === before) {
      packages.push({
        id: p.id,
        kind: p.kind,
        listing: p.listing,
        skills: p.skills,
        adaptations: Object.fromEntries(p.skills.map((s) => [s, adaptations[s] ?? {}])),
      });
    }
  }
  return { packages, skipped, errors };
}

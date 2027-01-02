// Lint rules for Agensi packages. Pure functions over in-memory files
// (Map of skill-relative posix path -> Buffer) so tests need no disk.
//
// A finding is {level: 'error' | 'warning', rule, message, skill?, file?}.
// Errors fail the build; warnings are only reported.

import path from 'node:path';
import yaml from 'js-yaml';

export const LIMITS = {
  zipBytes: 50 * 1024 * 1024,
  zipFiles: 1000,
  mcpBytes: 5 * 1024 * 1024,
  mcpFiles: 100,
  textFilesPerSkill: 200,
  textCharsPerSkill: 6_000_000,
  scriptBytes: 20 * 1024,
  titleChars: 60,
  summaryChars: 300,
  minFeatures: 3,
};

const BINARY_EXT = new Set(['exe', 'dll', 'so', 'dylib', 'bin', 'class', 'jar', 'pyc']);
const IMAGE_EXT = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'svg', 'pdf']);
const SCRIPT_EXT = new Set(['sh', 'bash', 'zsh', 'py', 'js', 'mjs', 'cjs', 'ts', 'ps1', 'rb', 'pl']);
const FORBIDDEN_DIRS = new Set(['node_modules', '.venv']);

const SECRET_PATTERNS = [
  ['AWS access key', /AKIA[0-9A-Z]{16}/g],
  ['private key block', /-----BEGIN [A-Z ]*PRIVATE KEY-----/g],
  ['GitHub token', /\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})/g],
  ['Slack token', /\bxox[abprs]-[A-Za-z0-9-]{10,}/g],
];

const INJECTION_PATTERNS = [
  /ignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+(?:instructions|prompts?)/i,
  /disregard\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\b/i,
  /forget\s+(?:all\s+)?(?:your|the|previous|prior)\s+(?:instructions|rules)/i,
  /override\s+(?:your|all)\s+(?:instructions|rules)/i,
  /\byou\s+are\s+now\s+(?:a|an|in|my|the|dan)\b/i,
];

export const ext = (file) => path.posix.extname(file).slice(1).toLowerCase();

/** 'binary' (never shipped), 'image' (shipped with a warning) or 'text'. */
export function classify(file, buf) {
  const e = ext(file);
  if (BINARY_EXT.has(e)) return 'binary';
  if (IMAGE_EXT.has(e)) return 'image';
  if (buf.includes(0)) return 'binary';
  return 'text';
}

const err = (rule, message, extra = {}) => ({ level: 'error', rule, message, ...extra });
const warn = (rule, message, extra = {}) => ({ level: 'warning', rule, message, ...extra });

/** Splits SKILL.md into {data, error}; data is the parsed frontmatter mapping. */
export function parseFrontmatter(text) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(text);
  if (!m) return { data: null, error: 'no frontmatter block' };
  try {
    const data = yaml.load(m[1]);
    if (!data || typeof data !== 'object') return { data: null, error: 'frontmatter is not a mapping' };
    return { data, error: null };
  } catch (e) {
    return { data: null, error: `frontmatter is not valid YAML (${e.reason ?? e.message})` };
  }
}

function lineOf(text, index) {
  let n = 1;
  for (let i = 0; i < index; i++) if (text.charCodeAt(i) === 10) n++;
  return n;
}

/** Relative references of a SKILL.md: markdown links and backticked references/ | scripts/ paths. */
export function skillReferences(text) {
  const refs = new Set();
  for (const m of text.matchAll(/\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g)) {
    let t = m[1];
    if (/^(?:[a-z][a-z0-9+.-]*:|#|\/)/i.test(t)) continue;
    t = t.split('#')[0].split('?')[0];
    if (t) refs.add(t);
  }
  for (const m of text.matchAll(/`((?:references|scripts)\/[^`\s]*)[^`]*`/g)) {
    const t = m[1].replace(/:\d+(?:-\d+)?$/, '').replace(/[.,;:]+$/, '');
    if (/[*<>{}$[\]|]/.test(t) || !t) continue;
    refs.add(t);
  }
  return [...refs];
}

/**
 * @param {{name: string, files: Map<string, Buffer>, allowSecretPaths?: string[]}} skill
 */
export function lintSkill({ name, files, allowSecretPaths = [] }) {
  const findings = [];
  const E = (rule, message, file) => findings.push(err(rule, message, { skill: name, ...(file ? { file } : {}) }));
  const W = (rule, message, file) => findings.push(warn(rule, message, { skill: name, ...(file ? { file } : {}) }));
  const allow = new Set(allowSecretPaths);

  const skillMd = files.get('SKILL.md');
  if (!skillMd) {
    E('skill-md-missing', 'SKILL.md is missing');
  } else {
    const text = skillMd.toString('utf8');
    const { data, error } = parseFrontmatter(text);
    if (!data) E('frontmatter', `SKILL.md: ${error}`, 'SKILL.md');
    else {
      if (data.name !== name) E('frontmatter-name', `SKILL.md frontmatter name "${data.name}" does not match folder "${name}"`, 'SKILL.md');
      if (typeof data.description !== 'string' || !data.description.trim()) W('frontmatter-description', 'SKILL.md has no description', 'SKILL.md');
    }
    for (const ref of skillReferences(text)) {
      const target = path.posix.normalize(ref).replace(/\/$/, '');
      const exists = files.has(target) || [...files.keys()].some((f) => f.startsWith(`${target}/`));
      if (!exists) E('missing-reference', `SKILL.md references "${ref}", which is not in the package`, 'SKILL.md');
    }
  }

  let textFiles = 0;
  let textChars = 0;
  for (const [file, buf] of [...files].sort(([a], [b]) => (a < b ? -1 : 1))) {
    const dirs = file.split('/').slice(0, -1);
    const forbidden = dirs.find((d) => FORBIDDEN_DIRS.has(d));
    if (forbidden) {
      E('forbidden-dir', `${forbidden}/ must not be shipped`, file);
      continue;
    }
    const kind = classify(file, buf);
    if (kind === 'binary') {
      E('binary-file', 'binary or executable file', file);
      continue;
    }
    if (kind === 'image') {
      W('image-file', 'images and PDFs cannot be read by agents', file);
      continue;
    }
    const text = buf.toString('utf8');
    if (file !== 'SKILL.md') textFiles++;
    textChars += text.length;

    if (!allow.has(file)) {
      for (const [label, re] of SECRET_PATTERNS) {
        for (const m of text.matchAll(re)) {
          E('secret', `${label} pattern at line ${lineOf(text, m.index)} (${m[0].slice(0, 4)}...)`, file);
        }
      }
    }
    for (const re of INJECTION_PATTERNS) {
      const m = re.exec(text);
      if (m) E('prompt-injection', `phrase "${m[0]}" at line ${lineOf(text, m.index)}`, file);
    }

    if (SCRIPT_EXT.has(ext(file))) {
      if (buf.length > LIMITS.scriptBytes) {
        W('script-size', `script is ${Math.round(buf.length / 1024)} KB (over ${LIMITS.scriptBytes / 1024} KB)`, file);
      }
      const e = ext(file);
      const shell = ['sh', 'bash', 'zsh'].includes(e);
      const sibling = shell
        ? /^\s*(?:source|\.)\s+\S+/m.exec(text) ?? /\bBASH_SOURCE\b|dirname\s+"?\$\{?0\b/.exec(text)
        : ['js', 'mjs', 'cjs', 'ts'].includes(e)
          ? /(?:\bfrom\s+|\brequire\()['"]\.{1,2}\//.exec(text) ?? /\b__dirname\b|import\.meta\.url/.exec(text)
          : e === 'py'
            ? /^\s*from\s+\.\w*\s+import\b/m.exec(text) ?? /\b__file__\b/.exec(text)
            : null;
      // Besides source/import, a script that locates its own directory almost always uses sibling files.
      if (sibling) W('script-sibling', `script depends on sibling files (${sibling[0].trim()}); Agensi runs scripts alone from a temp file`, file);
      const network = shell ? /\b(curl|wget|sudo|base64)\b/.exec(text) : /\b(curl|wget|sudo|base64)\b|\bfetch\s*\(/.exec(text);
      if (network) W('script-risky-command', `script uses "${network[0].trim()}"`, file);
    }
  }
  if (textFiles > LIMITS.textFilesPerSkill) E('too-many-text-files', `${textFiles} text files besides SKILL.md (limit ${LIMITS.textFilesPerSkill})`);
  if (textChars > LIMITS.textCharsPerSkill) E('too-much-text', `${textChars} characters of text (limit ${LIMITS.textCharsPerSkill})`);
  return findings;
}

/** Archive-level limits. */
export function lintArchive({ fileCount, zipBytes }) {
  const findings = [];
  if (zipBytes > LIMITS.zipBytes) findings.push(err('zip-size', `zip is ${zipBytes} bytes (limit ${LIMITS.zipBytes})`));
  if (fileCount > LIMITS.zipFiles) findings.push(err('zip-files', `${fileCount} files (limit ${LIMITS.zipFiles})`));
  if (fileCount > LIMITS.mcpFiles) findings.push(warn('mcp-files', `${fileCount} files exceed the ${LIMITS.mcpFiles}-file limit of the MCP submission route`));
  if (zipBytes > LIMITS.mcpBytes) findings.push(warn('mcp-size', `zip is over ${LIMITS.mcpBytes / 1024 / 1024} MB, the limit of the MCP submission route`));
  return findings;
}

const KEBAB = /^[a-z0-9]+(?:-[a-z0-9]+)+$/;
const URL_RE = /https?:\/\//i;

function stringsOf(value, out = []) {
  if (typeof value === 'string') out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => stringsOf(v, out));
  else if (value && typeof value === 'object') Object.values(value).forEach((v) => stringsOf(v, out));
  return out;
}

/** Validates a listing sheet (parsed YAML). */
export function lintListing(listing, label = 'listing') {
  const findings = [];
  const E = (rule, message) => findings.push(err(rule, `${label}: ${message}`, { file: label }));
  if (!listing || typeof listing !== 'object') {
    E('listing', 'must be a mapping');
    return findings;
  }
  const title = typeof listing.title === 'string' ? listing.title.trim() : '';
  if (!title) E('listing-title', 'title is required');
  else {
    if (title.length > LIMITS.titleChars) E('listing-title', `title is ${title.length} chars (max ${LIMITS.titleChars})`);
    if (KEBAB.test(title)) E('listing-title', 'title must be human-readable, not kebab-case');
  }
  const summary = typeof listing.summary === 'string' ? listing.summary.trim() : '';
  if (!summary) E('listing-summary', 'summary is required');
  else if (summary.length > LIMITS.summaryChars) E('listing-summary', `summary is ${summary.length} chars (max ${LIMITS.summaryChars})`);
  const features = Array.isArray(listing.features) ? listing.features.filter((f) => typeof f === 'string' && f.trim()) : [];
  if (features.length < LIMITS.minFeatures) E('listing-features', `needs at least ${LIMITS.minFeatures} features, got ${features.length}`);
  if (typeof listing.category !== 'string' || !listing.category.trim()) E('listing-category', 'category is required');
  if (!Array.isArray(listing.tags) || listing.tags.length === 0 || !listing.tags.every((t) => typeof t === 'string' && t)) {
    E('listing-tags', 'tags must be a non-empty list of strings');
  }
  if (typeof listing.price !== 'number' || !(listing.price >= 0)) E('listing-price', 'price must be a number >= 0');
  if (typeof listing.license !== 'string' || !listing.license.trim()) E('listing-license', 'license is required');
  if (stringsOf(listing).some((s) => URL_RE.test(s))) E('listing-url', 'listing text must not contain http:// or https:// URLs');
  return findings;
}

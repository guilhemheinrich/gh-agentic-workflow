# Agensi packager

Turns selected repo skills into ZIPs that follow the Agensi marketplace upload
format, plus a listing sheet, so a human can upload them by hand. Sources under
`skills/` are only read; everything is built from a temporary staged copy.

```bash
npm run build:agensi                                   # -> dist-agensi/ (gitignored)
node scripts/agensi-pack/build.mjs --out /tmp/x --version 1.2.0 --only audit-database
npm run test:agensi
```

Exit code is 1 when the configuration or any lint rule reports an error.

## Configuration: `agensi/packages.yml`

```yaml
packages:
  - id: audit-database
    kind: skill            # skill | pack
    listing: agensi/listings/audit-database.yml
    skills: [audit-database]
    enabled: true          # false: skipped, not built, not an error
adaptations:               # per skill, applied to the staged copy only
  some-skill:
    exclude: ["fixtures/**"]        # globs relative to the skill folder
    overlay: agensi/overlays/some-skill   # directory copied over the staged skill
    allowSecretPaths: ["references/x.md"] # paths allowed to match a secret pattern
```

Hard errors: a skill must be a `type: skill` asset of `asset-registry.yml` at
`skills/<name>/`; a skill whose registry `plugin` is in `privatePlugins` of
`scripts/plugin-builder/config.json` is refused; `kind: skill` takes exactly 1
skill, `kind: pack` takes 2..50; package ids are unique.

## Listing sheet: `agensi/listings/<id>.yml`

Fields: `title` (max 60 chars, human readable, not kebab-case), `summary` (max
300 chars), `category`, `tags`, `features` (at least 3), `price` (number, 0 =
free), `license`, optional `version`. No `http://` or `https://` text anywhere.
The version is `--version`, else the listing's `version`, else `1.0.0`.

## Output

Per enabled package, in `<out>/<id>/`:

| File | Content |
|---|---|
| `<id>.zip` | the upload; not written when there are lint errors |
| `listing.md` | rendered listing, to paste into the Agensi form |
| `submit.json` | title, summary, category, tags, features, price, license, version, zip sha256, file count, size |
| `report.json` | lint errors and warnings |

Plus `<out>/manifest.json` listing every package built.

ZIP layout: `kind: skill` gives one top-level folder `<skill>/SKILL.md` plus the
companion files; `kind: pack` gives `README.md` (first line `# <pack title>`),
`skills/<name>/...` and `shared/` when `skills/shared/` exists. The archive is
deterministic: sorted entries, fixed mtime (1980-01-01), fixed mode 644, own
ZIP writer (`zlib` deflate + CRC32), so a repeated build has the same sha256.

## CI visibility

- **Annotations** (`annotations.mjs`): when `GITHUB_ACTIONS=true`, `build.mjs` also
  prints one workflow command per lint finding after the normal output,
  `::error title=Agensi <rule>::<skill>/<file>: <message>` or `::warning ...`
  (`%`, CR and LF escaped as GitHub requires). GitHub shows them on the run page.
  Outside Actions nothing extra is printed.
- **Job summary** (`summary.mjs`): `node scripts/agensi-pack/summary.mjs [outDir]`
  prints markdown from `manifest.json` and each `<id>/report.json`: a table
  (package, version, status, errors, warnings) and a bullet list of findings
  (level, rule, file, message). Missing files are tolerated. The workflow appends
  it to `$GITHUB_STEP_SUMMARY` in an `if: always()` step, so it also runs when the
  build failed.

## Staging

- SKILL.md frontmatter: `name` is forced to the folder name (a warning says when it
  changed) and `version` is injected. Nothing else in the frontmatter is touched.
- Text files are normalized from CRLF to LF, so a Windows checkout and a CI
  checkout give the same bytes.
- `.DS_Store`, `__pycache__/` and `*.pyc` are skipped silently; symlinks are refused.
  `node_modules/` and `.venv/` are copied on purpose so the lint can refuse them.

## Lint

Errors (build fails): SKILL.md missing or frontmatter name different from the
folder; zip over 50 MB or 1000 files; binary files (`exe dll so dylib bin class
jar pyc`, `node_modules/`, `.venv/`, NUL bytes outside images and PDFs); more than
200 text files besides SKILL.md or 6,000,000 characters of text per skill; secret
patterns (AWS key, private key block, GitHub tokens, Slack tokens; matches are
reported redacted); prompt-injection phrases; listing violations; relative
references in SKILL.md (markdown links, backticked `references/...` and
`scripts/...`) missing from the package.

Warnings (reported only): script over 20 KB; script that `source`s or imports a
sibling, or locates its own directory (`BASH_SOURCE`, `dirname "$0"`,
`__dirname`, `__file__`), because Agensi runs scripts alone from a temp file;
`curl`, `wget`, `sudo`, `base64` or `fetch(` in scripts; more than 100 files or
5 MB (limits of the MCP submission route); images and PDFs (agents cannot read them).

Known blind spots: a script that reaches a sibling in another way (a path built
from a variable, files mounted into a container) is not detected; backticked
references containing glob or placeholder characters are ignored.

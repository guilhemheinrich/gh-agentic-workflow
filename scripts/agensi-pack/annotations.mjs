// GitHub Actions workflow commands for lint findings.

/** Escapes a workflow command message (data part). */
export function escapeData(s) {
  return String(s).replace(/%/g, '%25').replace(/\r/g, '%0D').replace(/\n/g, '%0A');
}

/** Escapes a workflow command property value (also `:` and `,`). */
export function escapeProperty(s) {
  return escapeData(s).replace(/:/g, '%3A').replace(/,/g, '%2C');
}

/** One `::error` / `::warning` line for a finding. */
export function formatAnnotation(finding) {
  const cmd = finding.level === 'error' ? 'error' : 'warning';
  const where = [finding.skill, finding.file].filter(Boolean).join('/');
  const text = `${where ? `${where}: ` : ''}${finding.message}`;
  return `::${cmd} title=${escapeProperty(`Agensi ${finding.rule}`)}::${escapeData(text)}`;
}

/** Annotation lines for all findings; empty unless env.GITHUB_ACTIONS === 'true'. */
export function annotationLines(findings, env = process.env) {
  if (env.GITHUB_ACTIONS !== 'true') return [];
  return findings.map(formatAnnotation);
}

/* checkPanel.js — "How this was checked": what each agent did and found. */
import { esc } from './utils/html.js';

const ICONS = { done: '✓', partial: '!', skipped: '–', failed: '✕' };
const PROBLEMS = {
  unsupported: 'Not backed by a source',
  wrong_source: 'Wrong source',
  missing_citation: 'Missing citation',
  style: 'Citation format'
};
const KINDS = { brief: 'Your brief', document: 'Document', web: 'Web page', library: 'Example only' };

const seconds = ms => ms < 1000 ? '<1s' : `${Math.round(ms / 1000)}s`;

export function checkPanelHtml(trace) {
  if (!trace) return '';
  const stages = trace.stages.map(s => `
    <li class="check-stage ${esc(s.status)}">
      <span class="check-icon" aria-hidden="true">${ICONS[s.status] || ''}</span>
      <span><strong>${esc(s.label)}</strong><br><span class="check-detail">${esc(s.detail)}</span></span>
      <span class="check-time">${s.status === 'skipped' ? 'skipped' : seconds(s.duration_ms)}</span>
    </li>`).join('');

  const open = trace.issues.filter(i => !i.fixed);
  const issues = [...open, ...trace.issues.filter(i => i.fixed)].map(i => `
    <li class="check-issue">
      <span class="check-tag ${i.fixed ? 'fixed' : esc(i.severity)}">${i.fixed ? 'changed' : esc(i.severity)}</span>
      <span><strong>${esc(PROBLEMS[i.problem] || i.problem)}:</strong> “${esc(i.claim)}”
        <span class="check-detail">${esc(i.detail)}</span></span>
    </li>`).join('');

  // A web page shows its title and, when that differs, the link it came from.
  const sources = trace.sources.map(s => {
    const link = s.url && s.url !== s.title ? ` <span class="check-detail">${esc(s.url)}</span>` : '';
    return `<li>${esc(KINDS[s.kind] || s.kind)}: ${esc(s.title)}${link}</li>`;
  }).join('');

  return `
    <section class="check-panel" aria-label="How this was checked">
      <h3>How this was checked</h3>
      <p class="check-summary">
        ${trace.issues_found} problem${trace.issues_found === 1 ? '' : 's'} found, ${trace.issues_fixed} changed,
        ${open.length} left for you to review. ${trace.llm_calls} AI calls.
      </p>
      <ul class="check-stages">${stages}</ul>
      ${issues ? `<details ${open.length ? 'open' : ''}><summary>Problems found</summary><ul>${issues}</ul></details>` : ''}
      ${sources ? `<details><summary>Sources used (${trace.sources.length})</summary><ul class="check-sources">${sources}</ul></details>` : ''}
      <p class="check-note">AI can miss mistakes. Check facts and references before you publish.</p>
    </section>`;
}

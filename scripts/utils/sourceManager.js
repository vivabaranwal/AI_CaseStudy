/* utils/sourceManager.js — Cards for added links and files */
import { esc } from './html.js';

function detectType(url) {
  const u = url.toLowerCase();
  if (['scholar', 'jstor', '.edu', 'ncbi', 'pubmed'].some(k => u.includes(k))) return 'academic';
  if (['annual', 'investor', 'report', 'ibef'].some(k => u.includes(k))) return 'report';
  if (['about', 'corp.'].some(k => u.includes(k))) return 'company';
  return 'news';
}

function truncateUrl(url, max = 52) {
  let shown = url;
  try { const u = new URL(url); shown = u.hostname + u.pathname; } catch { /* show as typed */ }
  return shown.length > max ? shown.slice(0, max) + '…' : shown;
}

export function renderSourceCard(url, containerId, onRemove) {
  const type  = detectType(url);
  const label = type.charAt(0).toUpperCase() + type.slice(1);
  const card  = document.createElement('div');
  card.className = 'source-card';
  card.innerHTML = `
    <span class="source-url" title="${esc(url)}">${esc(truncateUrl(url))}</span>
    <span class="source-badge-type type-${type}">${label}</span>
    <button class="source-remove" title="Remove" aria-label="Remove link">×</button>`;
  card.querySelector('.source-remove').addEventListener('click', () => { card.remove(); onRemove(url); });
  document.getElementById(containerId).appendChild(card);
}

export function renderFileCard(file, containerId, { icon = 'file-text', badge = '', onRemove }) {
  const card = document.createElement('div');
  card.className = 'pdf-card';
  card.innerHTML = `
    <div class="pdf-icon"><i data-lucide="${icon}"></i></div>
    <div><div class="pdf-name">${esc(file.name)}</div>
      <div class="pdf-size">${Math.max(1, Math.round(file.size / 1024))} KB</div></div>
    ${badge ? `<span class="source-badge-type type-report">${esc(badge)}</span>` : ''}
    <button class="source-remove" title="Remove" aria-label="Remove file">×</button>`;
  card.querySelector('.source-remove').addEventListener('click', () => { card.remove(); onRemove(file); });
  document.getElementById(containerId).appendChild(card);
}

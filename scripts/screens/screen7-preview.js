/* screens/screen7-preview.js */
import { showScreen } from '../router.js';
import { formState } from '../formState.js';
import { checkPanelHtml } from '../checkPanel.js';
import { saveUrl } from '../utils/download.js';
import { CITATION_LABELS, LENGTH_LABELS, TONE_LABELS, labelFor } from '../labels.js';

export function initScreen7() {
    const el = document.getElementById('screen-7');
    if (!el) return;

    el.innerHTML = `
    <div class="screen-content preview-screen">
      <div class="preview-success-icon">&#10003;</div>
      <h1 id="preview-company-name" class="preview-company-title">Company Name</h1>
      <p class="preview-subtitle">Your case study is ready to review</p>
      <p id="preview-summary" class="preview-meta">Standard case &middot; Academic tone &middot; APA citations</p>

      <div class="preview-actions">
        <button id="preview-download-word" class="btn-primary">
          Download Word Document
        </button>
        <button id="preview-continue-btn" class="btn-outline">
          View Export Options &rarr;
        </button>
      </div>

      ${checkPanelHtml(formState.trace)}

      <button data-action="start-over" class="preview-start-over-link">Start over</button>
    </div>`;

    // Populate company name
    const companyEl = document.getElementById('preview-company-name');
    if (companyEl) {
        companyEl.textContent = formState.step1?.companyName || 'Your Company';
    }

    // Populate preferences summary
    const summaryEl = document.getElementById('preview-summary');
    if (summaryEl) {
        const prefs = formState.step4 || {};
        const lenLabel  = labelFor(LENGTH_LABELS,   prefs.caseLength,    'Standard');
        const toneLabel = labelFor(TONE_LABELS,     prefs.tone,          'Academic');
        const citeLabel = labelFor(CITATION_LABELS, prefs.citationStyle, 'General (No Citation)');
        summaryEl.textContent = `${lenLabel} · ${toneLabel} tone · ${citeLabel}`;
    }

    // Wire download word button
    const downloadWordBtn = document.getElementById('preview-download-word');
    if (downloadWordBtn) {
        downloadWordBtn.addEventListener('click', () => {
            saveUrl(formState.generatedFileUrl, formState.generatedFileName);
        });
    }

    // Wire continue to export button
    const continueBtn = document.getElementById('preview-continue-btn');
    if (continueBtn) {
        continueBtn.addEventListener('click', () => {
            document.dispatchEvent(new CustomEvent('caseiq:show-export-screen'));
            showScreen(8);
        });
    }
}

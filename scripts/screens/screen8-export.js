import { formState } from '../formState.js';
import { launchConfetti } from '../utils/animations.js';
import { checkPanelHtml } from '../checkPanel.js';
import { exportPdf } from '../api.js';
import { saveBlob, saveUrl } from '../utils/download.js';
import { buildBibtex } from '../bibtex.js';

let _confettiFired = false;

export function initScreen8() {
  const el = document.getElementById('screen-8');
  el.innerHTML = `
    <div class="export-wrap">
      <div class="export-watermark">CaseIQ</div>
      <div class="export-success-icon"><i data-lucide="check-circle"></i></div>
      <h1 class="export-heading">Your case study is ready.</h1>
      <p class="export-sub">Formatted in the IFQM structure. Check facts and references before you publish.</p>
      <div class="export-btns">
        <button class="btn-export outline" id="view-case-btn">
          <i data-lucide="eye"></i> View Generated Case Study
        </button>
        <button class="btn-export filled" id="e8-word">
          <i data-lucide="file-text"></i> Download as Word (.docx)
        </button>
        <button class="btn-export outline" id="e8-pdf">
          <i data-lucide="file"></i> Download as PDF
        </button>
        <button class="btn-export outline" id="e8-bib">
          <i data-lucide="link"></i> Export citations (.bib)
        </button>
        <button class="btn-export outline" id="e8-teach" style="display:none">
          <i data-lucide="book-open"></i> Download teaching note (.docx)
        </button>
      </div>
      <p class="export-msg" id="e8-msg" role="status"></p>
      ${checkPanelHtml(formState.trace)}
      <div style="margin-top:20px;text-align:center">
        <button class="btn-link" data-action="start-over" style="color:var(--color-text-muted);font-size:13px">Start over</button>
      </div>
      <p class="export-footer">Built for IFQM Banglore by <a href="https://vivabaranwal.vercel.app/" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;">Viva Baranwal</a></p>
    </div>`;

  lucide.createIcons();

  // Show the teaching note button if there is one
  if (formState.generatedTeachingNoteUrl) {
    document.getElementById('e8-teach').style.display = 'flex';
  }

  // Confetti — once
  if (!_confettiFired) { _confettiFired = true; setTimeout(launchConfetti, 300); }

  // View case study button modal handler
  const viewBtn = document.getElementById('view-case-btn');
  if (viewBtn) {
    viewBtn.addEventListener('click', () => {
      const overlay = document.getElementById('case-modal-overlay');
      const content = document.getElementById('modal-case-content');
      const title = document.getElementById('modal-company-name');

      if (!formState.generatedCaseText) {
        alert('Content no longer available — please generate again');
        return;
      }

      title.textContent = (formState.step1?.companyName || 'Case Study') + ' — Case Study';

      // The text comes from an AI model, so it is only ever inserted as text.
      content.replaceChildren(...formState.generatedCaseText.split('\n').map(_line).filter(Boolean));
      overlay.style.display = 'flex';
      document.body.style.overflow = 'hidden';
    });
  }

  const msg = document.getElementById('e8-msg');

  document.getElementById('e8-word').addEventListener('click',
    () => saveUrl(formState.generatedFileUrl, formState.generatedFileName));
  document.getElementById('e8-teach').addEventListener('click',
    () => saveUrl(formState.generatedTeachingNoteUrl, formState.generatedTeachingNoteFileName));
  document.getElementById('e8-bib').addEventListener('click', () => {
    const name = formState.generatedFileName.replace(/case_study\.docx$/, 'bibliography.bib');
    saveBlob(new Blob([buildBibtex(formState)], { type: 'application/x-bibtex;charset=utf-8' }), name);
  });

  const pdfBtn = document.getElementById('e8-pdf');
  pdfBtn.addEventListener('click', async () => {
    pdfBtn.disabled = true;
    msg.textContent = 'Creating the PDF…';
    try {
      saveBlob(await exportPdf(formState.caseId), formState.generatedFileName.replace(/\.docx$/, '.pdf'));
      msg.textContent = '';
    } catch (error) {
      msg.textContent = error.message;
    } finally {
      pdfBtn.disabled = false;
    }
  });
}

const HEADERS = new Set(['BACKGROUND', 'CHALLENGE', 'ROOT CAUSE ANALYSIS', 'INTERVENTION / APPROACH', 'INTERVENTION',
  'IMPLEMENTATION', 'RESULTS AND IMPACT', 'RESULTS', 'RECOMMENDATIONS', 'FUTURE SCOPE', 'THEMES', 'REFERENCES',
  'WORKS CITED', 'BIBLIOGRAPHY', 'SOURCES']);

function _line(raw) {
  const line = raw.trim().replace(/^#{1,6}\s*/, '').replace(/\*\*(.*?)\*\*/g, '$1');
  if (!line) return null;
  const isHeader = HEADERS.has(line.replace(/:$/, '').toUpperCase());
  const el = document.createElement(isHeader ? 'h2' : 'p');
  el.className = isHeader ? 'modal-section-header' : 'modal-paragraph';
  el.textContent = line;
  return el;
}

/* screens/screen5-review.js */
import { formState } from '../formState.js';
import { showScreen } from '../router.js';
import { showProgress, startGeneration, stopGeneration } from './screen6-generation.js';
import { generateCase } from '../api.js';
import { esc } from '../utils/html.js';
import { DOCX, base64Url, saveUrl } from '../utils/download.js';
import { CITATION_LABELS, LENGTH_LABELS, HOOK_LABELS } from '../labels.js';


const LEN = LENGTH_LABELS;
const HOOK = HOOK_LABELS;
const citationLabels = CITATION_LABELS;

export function initScreen5() {
  const s1 = formState.step1;
  const s2 = formState.step2;
  const s3 = formState.step3;
  const s4 = formState.step4;

  const citationDisplay = citationLabels[s4.citationStyle] || s4.citationStyle || 'General';

  const challengeShort = (s2.challengeText || '').slice(0, 200);
  const hasMore = (s2.challengeText || '').length > 200;

  document.getElementById('screen-5').innerHTML = `
    <div class="page-wrap page-wrap-narrow">
      <div class="label-rose" style="margin-bottom:16px">Review your inputs</div>
      <h2 style="margin-bottom:28px">Review &amp; Confirm</h2>

      <!-- Card 1: Company -->
      <div class="review-card">
        <div class="review-card-hd">
          <span class="review-card-title">Company</span>
          <button class="btn-link rev-edit" data-goto="1">Edit</button>
        </div>
        <div class="review-kv-grid">
          ${_kv('Name',      s1.companyName    || '—')}
          ${_kv('Industry',  s1.industry       || '—')}
          ${_kv('Period',    `${s1.timePeriodFrom||'—'} – ${s1.timePeriodTo||'—'}`)}
        </div>
      </div>

      <!-- Card 2: Challenge -->
      <div class="review-card">
        <div class="review-card-hd">
          <span class="review-card-title">Challenge</span>
          <button class="btn-link rev-edit" data-goto="2">Edit</button>
        </div>
        <p class="rev-challenge-text">
          ${esc(challengeShort) || '(not provided)'}${hasMore ? `<span id="rv-more" style="display:none">${esc(s2.challengeText.slice(200))}</span>` : ''}
          ${hasMore ? '<button class="show-more-btn" id="rv-show-more">show more</button>' : ''}
        </p>
      </div>

      <!-- Card 3: Sources -->
      <div class="review-card">
        <div class="review-card-hd">
          <span class="review-card-title">Sources</span>
          <button class="btn-link rev-edit" data-goto="3">Edit</button>
        </div>
        <div class="review-kv-grid">
          ${_kv('Manual URLs',    s3.manualURLs.length)}
          ${_kv('Documents',  s3.manualPDFs.length)}
          ${_kv('Audio / Video',  s3.audioVideoFiles.length)}
          ${_kv('Transcripts',    s3.transcriptFiles.length)}
        </div>
      </div>

      <!-- Card 4: Preferences -->
      <div class="review-card">
        <div class="review-card-hd">
          <span class="review-card-title">Preferences</span>
          <button class="btn-link rev-edit" data-goto="4">Edit</button>
        </div>
        <div class="review-kv-grid">
          ${_kv('Length',       LEN[s4.caseLength] || s4.caseLength)}
          ${_kv('Tone',         s4.tone)}
          ${_kv('Teaching Note',s4.includeTeachingNote ? 'Yes' : 'No')}
          ${_kv('Citations',    citationDisplay)}
          ${_kv('Review First',  s4.sectionApproval     ? 'Yes' : 'No')}
          ${_kv('Hook Style',   HOOK[s4.hookStyle] || s4.hookStyle)}
          ${_kv('Language',     s4.language)}
        </div>
      </div>

      <!-- CTA -->
      <div class="begin-cta">
        <button class="btn-primary full" id="s5-begin" style="font-size:18px;padding:18px 32px">
          Begin Generation <i data-lucide="zap"></i>
        </button>
        <p class="begin-sub">Usually a few minutes, depending on case length.</p>
        <div id="generation-error" role="alert" style="color: #ff6b6b; text-align: center; margin-top: 12px; font-size: 14px; font-weight: 500;"></div>
      </div>

      <div class="action-row">
        <button class="btn-back" data-action="back">
          <i data-lucide="arrow-left"></i> Back
        </button>
        <div></div>
      </div>
    </div>`;

  lucide.createIcons();

  document.querySelectorAll('.rev-edit[data-goto]').forEach(btn => {
    btn.addEventListener('click', () => showScreen(parseInt(btn.dataset.goto)));
  });

  const moreBtn = document.getElementById('rv-show-more');
  if (moreBtn) {
    moreBtn.addEventListener('click', () => {
      document.getElementById('rv-more').style.display = 'inline';
      moreBtn.style.display = 'none';
    });
  }


  document.getElementById('s5-begin').addEventListener('click', async () => {
    const btn = document.getElementById('s5-begin');
    const errDiv = document.getElementById('generation-error');
    if (errDiv) errDiv.textContent = '';

    // Show generation screen immediately and start visuals
    showScreen(6);
    startGeneration();

    const { step1, step2, step3, step4 } = formState;
    const payload = new FormData();
    payload.append('company_name', step1.companyName);
    payload.append('industry', step1.industry);
    payload.append('period_from', step1.timePeriodFrom);
    payload.append('period_to', step1.timePeriodTo);
    payload.append('challenge_text', step2.challengeText);
    payload.append('protagonist_name', step2.protagonistName);
    payload.append('protagonist_title', step2.protagonistTitle);
    payload.append('preferences', JSON.stringify(step4));
    payload.append('urls', JSON.stringify(step3.manualURLs));
    // Audio and video are not transcribed, so they are not sent.
    [...step3.manualPDFs, ...step3.transcriptFiles].forEach(f => payload.append('files', f));

    btn.disabled = true; // one request per click, also if the visitor comes back here
    try {
        const data = await generateCase(payload, showProgress);

        // Kept in memory only; cleared on reload.
        formState.caseId = data.case_id;
        formState.trace = data.trace;
        formState.generatedCaseText = data.case_text;
        formState.generatedFileName = data.filename;
        formState.generatedFileUrl = base64Url(data.docx_base64, DOCX);
        formState.generatedTeachingNoteUrl =
            data.teaching_note_base64 ? base64Url(data.teaching_note_base64, DOCX) : null;
        formState.generatedTeachingNoteFileName = data.teaching_note_filename;

        saveUrl(formState.generatedFileUrl, formState.generatedFileName);
        stopGeneration();

        // "Review Before Export" (step4.sectionApproval): when on, stop at the
        // preview screen; when off, go straight to the export options.
        if (formState.step4.sectionApproval) {
            document.dispatchEvent(new CustomEvent('caseiq:show-export'));
            showScreen(7);
        } else {
            document.dispatchEvent(new CustomEvent('caseiq:show-export-screen'));
            showScreen(8);
        }

    } catch (error) {
        console.error('Generation failed:', error);
        stopGeneration();
        showScreen(5);
        if (errDiv) errDiv.textContent = error.message;
    } finally {
        btn.disabled = false;
    }
  });
}

function _kv(key, val) {
  return `<div><div class="rv-key">${key}</div><div class="rv-val">${esc(val)}</div></div>`;
}

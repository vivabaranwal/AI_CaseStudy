/* screens/screen0-landing.js */
import { showScreen } from '../router.js';

export function initScreen0() {
  const el = document.getElementById('screen-0');
  el.innerHTML = `
    <div class="hero">
      <div class="hero-eyebrow">
        <span class="hero-eyebrow-dot"></span>
        IFQM-aligned AI case study generator
      </div>
      <h1>Turn company data into <span class="accent">source-checked</span> case studies.</h1>
      <p class="hero-sub">
        Upload reference materials, outline the core strategic challenge, and select your citation style — CaseIQ drafts a structured business case study, checks it against your sources, and shows you what it found.
      </p>
      <div class="stat-pills">
        <div class="stat-pill"><span class="stat-dot rose"></span> Minutes, not days</div>
        <div class="stat-pill"><span class="stat-dot green"></span> Claims checked against sources</div>
        <div class="stat-pill"><span class="stat-dot amber"></span> Free to use</div>
      </div>
      <div class="hero-btns">
        <button class="btn-primary" id="hero-start">
          <i data-lucide="sparkles"></i> Start generating
        </button>
        <button class="btn-outline" id="hero-how">
          See how it works
        </button>
      </div>
    </div>

    <div class="feature-grid">
      <div class="feature-card">
        <div class="feature-icon"><i data-lucide="list-ordered"></i></div>
        <div class="feature-title">5-Step Wizard</div>
        <div class="feature-desc">Guided input flow — company, challenge, sources, preferences, review. No guesswork.</div>
      </div>
      <div class="feature-card">
        <div class="feature-icon"><i data-lucide="brain"></i></div>
        <div class="feature-title">Multi-agent Pipeline</div>
        <div class="feature-desc">One agent writes from your sources, a second checks claims and citations, and serious problems get fixed.</div>
      </div>
      <div class="feature-card">
        <div class="feature-icon"><i data-lucide="download"></i></div>
        <div class="feature-title">Export Ready</div>
        <div class="feature-desc">Download as Word (.docx), PDF, or BibTeX. IFQM structure, six citation styles, optional teaching note.</div>
      </div>
    </div>

    <div class="landing-footer">
      Built for IFQM Banglore by <a href="https://vivabaranwal.vercel.app/" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:underline;">Viva Baranwal</a>
    </div>`;

  if (window.lucide) lucide.createIcons();

  document.getElementById('hero-start').addEventListener('click', () => showScreen(1));
  document.getElementById('hero-how').addEventListener('click', () => {
    document.querySelector('.feature-grid')?.scrollIntoView({ behavior: 'smooth' });
  });
}

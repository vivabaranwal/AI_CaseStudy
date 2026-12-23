/* about.js — Navbar "About" modal. Reuses the shared modal shell from index.html. */

const ABOUT_HTML = `
  <p style="margin-bottom:14px">
    <strong>CaseIQ</strong> turns company research into structured
    business case studies in the IFQM format.
  </p>
  <p style="margin-bottom:14px">
    Enter a company and the strategic challenge, optionally attach source PDFs
    and reference URLs, then choose your length, tone, and citation style.
    CaseIQ writes from your sources and exports a formatted Word document with an
    optional teaching note.
  </p>
  <p style="margin-bottom:14px">
    <strong>How it works:</strong> one AI agent writes a draft from your brief,
    files and links, with similar cases from a small library as examples. A second
    agent checks each claim and citation against those sources, and code checks the
    citation format. Serious problems get one round of fixes, and you see what was found.
  </p>
  <p style="margin-bottom:0; opacity:0.75; font-size:13px">
    Built for IFQM Bangalore by
    <a href="https://vivabaranwal.vercel.app/" target="_blank" rel="noopener noreferrer"
       style="color:inherit">Viva Baranwal</a> · SRM Q Club
  </p>`;

export function initAbout() {
  const link = document.getElementById('nav-about-link');
  if (!link) return;

  const overlay = document.getElementById('case-modal-overlay');
  const title   = document.getElementById('modal-company-name');
  const content = document.getElementById('modal-case-content');
  const closeBtn = document.getElementById('modal-close-btn');
  if (!overlay || !content) return;

  const close = () => { overlay.style.display = 'none'; document.body.style.overflow = ''; };

  link.style.cursor = 'pointer';
  link.addEventListener('click', () => {
    if (title) title.textContent = 'About CaseIQ';
    content.innerHTML = ABOUT_HTML;
    overlay.style.display = 'flex';
  });

  closeBtn?.addEventListener('click', close);
  overlay.addEventListener('click', (e) => { if (e.target === overlay) close(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && overlay.style.display === 'flex') close();
  });
}

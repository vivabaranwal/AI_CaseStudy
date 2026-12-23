/* screens/screen6-generation.js — Live progress, as reported by the server. */

const STAGES = [
  ['retrieve',        'Read the sources',            'Your brief, files, links and similar cases'],
  ['draft',           'Write the draft',             'The writer agent; usually the longest step'],
  ['check_citations', 'Check claims and citations',  'A separate checker compares the draft with the sources'],
  ['revise',          'Fix the problems found',      'Only if the checker finds something serious'],
  ['teaching_note',   'Write the teaching note',     'Only if you asked for one'],
  ['export',          'Build the Word files',        '']
];

let _clock = null;
let _seen = new Set();

export function initScreen6() {
  document.getElementById('screen-6').innerHTML = `
    <div class="gen-layout">
      <div>
        <div class="gen-title">Generating your case study…</div>
        <p class="gen-row-status" style="margin-bottom:12px" role="status" id="gen-status"></p>
        ${STAGES.map(([id, name, hint], i) => `
          <div class="gen-row" id="gr-${id}">
            <div class="gen-icon" id="gi-${id}">${i + 1}</div>
            <div class="gen-row-body">
              <div class="gen-row-name">${name}</div>
              <div class="gen-row-status" id="gs-${id}">${hint}</div>
            </div>
          </div>`).join('')}
        <div class="gen-progress-lbl">Elapsed: <span id="gen-elapsed">0s</span>. Keep this page open.</div>
      </div>
    </div>`;
}

export function startGeneration() {
  stopGeneration();
  initScreen6();
  _seen = new Set();
  const start = Date.now();
  _clock = setInterval(() => {
    const s = Math.floor((Date.now() - start) / 1000);
    document.getElementById('gen-elapsed').textContent = s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
  }, 1000);
  document.getElementById('gen-status').textContent = 'Sending your inputs…';
}

export function showProgress({ status, stage }) {
  document.getElementById('gen-status').textContent =
    status === 'queued' ? 'Waiting for a free slot on the server…' : '';
  const current = STAGES.findIndex(([id]) => id === stage);
  if (current < 0) return;
  _seen.add(stage);
  STAGES.forEach(([id], i) => {
    const icon = document.getElementById(`gi-${id}`);
    if (i < current) {
      // Optional steps the server never reported were not needed.
      const skipped = id === 'revise' && !_seen.has(id);
      icon.className = 'gen-icon done';
      icon.textContent = skipped ? '–' : '✓';
      document.getElementById(`gr-${id}`).classList.add('done');
    } else if (i === current) {
      icon.className = 'gen-icon running';
    }
  });
}

export function stopGeneration() {
  clearInterval(_clock);
  _clock = null;
}

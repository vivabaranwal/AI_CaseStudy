/* screens/screen3-sources.js */
import { formState } from '../formState.js';
import { showScreen } from '../router.js';
import { renderFileCard, renderSourceCard } from '../utils/sourceManager.js';

// Same limits as the server, so problems show up before anything is uploaded.
const MAX_FILES = 8;
const MAX_FILE_MB = 20;
const MAX_TOTAL_MB = 40;

const FILE_LISTS = {
  manualPDFs:      { list: 's3-pdf-list', input: 's3-pdf-inp', zone: 's3-dz',    types: ['pdf', 'png', 'jpg', 'jpeg'], sent: true },
  audioVideoFiles: { list: 's3-av-list',  input: 's3-av-inp',  zone: 's3-av-dz', types: ['mp3', 'mp4', 'wav', 'm4a', 'webm'] },
  transcriptFiles: { list: 's3-tr-list',  input: 's3-tr-inp',  zone: 's3-tr-dz', types: ['txt', 'docx', 'pdf'], sent: true }
};

export function initScreen3() {
  document.getElementById('screen-3').innerHTML = `
    <div class="page-wrap page-wrap-narrow">
      <h2 style="margin-bottom:8px">Sources</h2>
      <p class="text-muted" style="margin-bottom:32px">Add references for the AI to work from.</p>

      <!-- Card B: Manual URLs -->
      <div class="card" style="margin-bottom:20px">
        <div class="src-section-hd">
          <span class="src-section-title">Manual URL Sources</span>
        </div>
        <p style="font-size:13px;color:var(--color-text-muted);margin-bottom:12px">
          Add your own articles, company pages, or reports.
        </p>
        <div class="add-url-row">
          <input id="s3-url-inp" class="add-url-inp" type="url" placeholder="https://example.com/article" />
          <button class="add-url-btn" id="s3-url-add">Add URL</button>
        </div>
        <div id="s3-url-max" class="url-max-msg" style="display:none">Maximum 10 URLs reached.</div>
        <div id="s3-url-list"></div>
      </div>

      <!-- Card C: PDFs -->
      <div class="card" style="margin-bottom:20px">
        <div class="src-section-hd">
          <span class="src-section-title">Upload Additional Documents</span>
        </div>
        <div class="dropzone" id="s3-dz" style="min-height:100px">
          <input type="file" id="s3-pdf-inp" accept=".pdf,.png,.jpg,.jpeg" multiple />
          <div class="dz-icon"><i data-lucide="file-plus"></i></div>
          <div class="dz-title" style="font-size:14px">Drop PDFs or page photos here or click to browse</div>
          <div class="dz-sub">.pdf (up to 30 pages), .png, .jpg accepted, 20 MB each</div>
        </div>
        <div id="s3-pdf-list" style="margin-top:8px"></div>
      </div>

      <!-- Card D: Audio / Video Upload -->
      <div class="card" style="margin-bottom:20px">
        <div class="src-section-hd">
          <span class="src-section-title">Upload Audio or Video</span>
          <span class="src-badge-soon">Not yet transcribed</span>
        </div>
        <p style="font-size:13px;color:var(--color-text-muted);margin-bottom:12px">
          Interview recordings, press conference footage, earnings call recordings.
          <strong>Audio and video are not transcribed yet</strong> — these files are
          listed for your own reference only and are not sent to the AI. To include
          their content, paste a transcript into the Transcript box below.
        </p>
        <div class="dropzone" id="s3-av-dz" style="min-height:100px">
          <input type="file" id="s3-av-inp" accept=".mp3,.mp4,.wav,.m4a,.webm" multiple />
          <div class="dz-icon"><i data-lucide="mic"></i></div>
          <div class="dz-title" style="font-size:14px">Drop audio or video files here or click to browse</div>
          <div class="dz-sub">.mp3, .mp4, .wav, .m4a, .webm accepted</div>
        </div>
        <div id="s3-av-list" style="margin-top:8px"></div>
      </div>

      <!-- Card E: Transcript Upload -->
      <div class="card" style="margin-bottom:20px">
        <div class="src-section-hd">
          <span class="src-section-title">Upload Transcripts</span>
        </div>
        <p style="font-size:13px;color:var(--color-text-muted);margin-bottom:12px">
          Text transcripts of interviews, earnings calls, or press briefings
        </p>
        <div class="dropzone" id="s3-tr-dz" style="min-height:100px">
          <input type="file" id="s3-tr-inp" accept=".txt,.docx,.pdf" multiple />
          <div class="dz-icon"><i data-lucide="file-text"></i></div>
          <div class="dz-title" style="font-size:14px">Drop transcript files here or click to browse</div>
          <div class="dz-sub">.txt, .docx, .pdf accepted</div>
        </div>
        <div id="s3-tr-list" style="margin-top:8px"></div>
      </div>

      <div class="url-max-msg" id="s3-file-msg" role="alert"></div>
      <div class="sources-footer" id="s3-count">Total sources: 0 URLs, 0 documents, 0 audio/video, 0 transcripts</div>

      <div class="action-row">
        <button class="btn-back" data-action="back"><i data-lucide="arrow-left"></i> Back</button>
        <button class="btn-primary" id="s3-next">
          Next: Preferences <i data-lucide="arrow-right"></i>
        </button>
      </div>
    </div>`;

  lucide.createIcons();
  _bind3();
  _restore3();
  _updateCount3();
}

function _bind3() {
  // Card B: URL
  document.getElementById('s3-url-add').addEventListener('click', _addUrl3);
  document.getElementById('s3-url-inp').addEventListener('keydown', e => { if (e.key === 'Enter') _addUrl3(); });

  // Cards C–E: files
  Object.entries(FILE_LISTS).forEach(([key, { input, zone }]) => {
    const inp = document.getElementById(input);
    const dz  = document.getElementById(zone);
    inp.addEventListener('change', () => {
      [...inp.files].forEach(f => _addFile3(key, f));
      inp.value = ''; // lets the same file be chosen again after removal
    });
    dz.addEventListener('dragover',  ev => { ev.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', ev => {
      ev.preventDefault(); dz.classList.remove('dragover');
      [...ev.dataTransfer.files].forEach(f => _addFile3(key, f));
    });
  });

  document.getElementById('s3-next').addEventListener('click', () => showScreen(4));
}

function _addUrl3() {
  if (formState.step3.manualURLs.length >= 10) return;
  const inp = document.getElementById('s3-url-inp');
  const url = inp.value.trim();
  if (!url) return;
  if (!/^https?:\/\/[^\s<>"]+$/.test(url)) return _fileMsg('Enter a full link that starts with http:// or https://');
  if (formState.step3.manualURLs.includes(url)) return _fileMsg('That link is already in the list.');
  _fileMsg('');
  formState.step3.manualURLs.push(url);
  inp.value = '';
  renderSourceCard(url, 's3-url-list', removed => {
    formState.step3.manualURLs = formState.step3.manualURLs.filter(u => u !== removed);
    _updateCount3(); _checkLimit();
  });
  _updateCount3(); _checkLimit();
}

function _checkLimit() {
  const at = formState.step3.manualURLs.length >= 10;
  document.getElementById('s3-url-max').style.display = at ? 'block' : 'none';
  document.getElementById('s3-url-inp').disabled = at;
  document.getElementById('s3-url-add').disabled = at;
}

function _fileMsg(text) {
  document.getElementById('s3-file-msg').textContent = text;
}

function _addFile3(key, file) {
  const { types, sent } = FILE_LISTS[key];
  if (!types.includes(file.name.toLowerCase().split('.').pop())) {
    return _fileMsg(`${file.name}: this type is not accepted here. Use ${types.map(t => '.' + t).join(', ')}.`);
  }
  if (sent) {
    const all = [...formState.step3.manualPDFs, ...formState.step3.transcriptFiles];
    const total = all.reduce((sum, f) => sum + f.size, file.size);
    if (all.length >= MAX_FILES) return _fileMsg(`At most ${MAX_FILES} files can be used.`);
    if (file.size > MAX_FILE_MB * 1048576) return _fileMsg(`${file.name} is larger than ${MAX_FILE_MB} MB.`);
    if (total > MAX_TOTAL_MB * 1048576) return _fileMsg(`The files are larger than ${MAX_TOTAL_MB} MB in total.`);
  }
  _fileMsg('');
  formState.step3[key].push(file);
  _showFile3(key, file);
  if (window.lucide) lucide.createIcons();
  _updateCount3();
}

function _showFile3(key, file) {
  const isAv = key === 'audioVideoFiles';
  renderFileCard(file, FILE_LISTS[key].list, {
    icon: isAv ? 'mic' : 'file-text',
    badge: isAv ? 'Not sent' : '',
    onRemove: removed => {
      formState.step3[key] = formState.step3[key].filter(f => f !== removed);
      _updateCount3();
    }
  });
}

function _restore3() {
  const list = document.getElementById('s3-url-list');
  if (list) {
    list.innerHTML = '';
    formState.step3.manualURLs.forEach(url => {
      renderSourceCard(url, 's3-url-list', removed => {
        formState.step3.manualURLs = formState.step3.manualURLs.filter(u => u !== removed);
        _updateCount3(); _checkLimit();
      });
    });
  }

  Object.keys(FILE_LISTS).forEach(key => formState.step3[key].forEach(f => _showFile3(key, f)));

  _checkLimit();
  lucide.createIcons();
}

function _updateCount3() {
  const u  = formState.step3.manualURLs.length;
  const p  = formState.step3.manualPDFs.length;
  const av = formState.step3.audioVideoFiles.length;
  const tr = formState.step3.transcriptFiles.length;
  document.getElementById('s3-count').textContent =
    `Total sources: ${u} URL${u !== 1 ? 's' : ''}, ${p} document${p !== 1 ? 's' : ''}, ${av} audio/video, ${tr} transcript${tr !== 1 ? 's' : ''}`;
}

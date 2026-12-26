import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { cpSync, mkdtempSync, readFileSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

const root = new URL('../../', import.meta.url).pathname;

function build(url) {
  const dir = mkdtempSync(join(tmpdir(), 'caseiq-'));
  cpSync(join(root, 'scripts/write-runtime-config.mjs'), join(dir, 'w.mjs'));
  execFileSync('node', [join(dir, 'w.mjs')], { env: { ...process.env, CASEIQ_API_URL: url }, stdio: 'pipe' });
  return readFileSync(join(dir, 'runtime-config.js'), 'utf8');
}

test('the build writes the API address', () => {
  assert.equal(build('https://a-b.onrender.com/'), 'window.CASEIQ_API_URL = "https://a-b.onrender.com";\n');
  assert.equal(build(''), 'window.CASEIQ_API_URL = "";\n');
  assert.throws(() => build('http://a-b.onrender.com'));
  assert.throws(() => build('nonsense'));
});

test('no inline handlers or remote scripts, which the CSP would block', () => {
  const files = [join(root, 'index.html'), ...['', 'screens', 'utils'].flatMap(d =>
    readdirSync(join(root, 'scripts', d)).filter(f => f.endsWith('.js')).map(f => join(root, 'scripts', d, f)))];
  for (const file of files) {
    const text = readFileSync(file, 'utf8');
    assert.doesNotMatch(text, /\son(click|error|load)=/, file);
    assert.doesNotMatch(text, /<script[^>]+src="http/, file);
  }
});

test('the check panel escapes everything the AI wrote', async () => {
  const { checkPanelHtml } = await import(join(root, 'scripts/checkPanel.js'));
  const bad = '<img src=x onerror=alert(1)>';
  const html = checkPanelHtml({
    issues_found: 1, issues_fixed: 0, llm_calls: 3,
    stages: [{ label: bad, detail: bad, status: 'done', duration_ms: 5 }],
    issues: [{ claim: bad, detail: bad, problem: bad, severity: bad, fixed: false }],
    sources: [{ kind: 'web', title: bad, url: bad }]
  });
  assert.ok(!html.includes('<img'));
});

test('the check panel shows the link of a web page under its title', async () => {
  const { checkPanelHtml } = await import(join(root, 'scripts/checkPanel.js'));
  const html = checkPanelHtml({
    issues_found: 0, issues_fixed: 0, llm_calls: 3, stages: [], issues: [],
    sources: [{ kind: 'web', title: 'Zomato', url: 'https://en.wikipedia.org/wiki/Zomato' }, { kind: 'brief', title: 'Brief' }]
  });
  assert.match(html, /Web page: Zomato <span class="check-detail">https:\/\/en\.wikipedia\.org\/wiki\/Zomato<\/span>/);
  assert.match(html, /Your brief: Brief<\/li>/);
});

test('BibTeX lists links and references without inventing years', async () => {
  const { buildBibtex } = await import(join(root, 'scripts/bibtex.js'));
  const bib = buildBibtex({
    step1: { companyName: 'Acme' }, step3: { manualURLs: ['https://en.wikipedia.org/wiki/Acme'] },
    generatedCaseText: 'BACKGROUND\nText\n\nREFERENCES\nAcme Ltd. (2023). Annual report of the company.'
  });
  assert.match(bib, /@online\{wikipedia2/);
  assert.match(bib, /year {2}= \{2023\}/);
  assert.equal(bib.match(/@/g).length, 3);
});

test('the CSP allows both possible API hosts', () => {
  const { headers } = JSON.parse(readFileSync(join(root, 'vercel.json'), 'utf8'));
  const csp = headers[0].headers.find(h => h.key === 'Content-Security-Policy').value;
  assert.match(csp, /connect-src 'self' https:\/\/\*\.hf\.space https:\/\/\*\.onrender\.com;/);
});

test('the banner waits 90 seconds for a cold start, then gives up', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const banner = { hidden: true };
  globalThis.window = { CASEIQ_API_URL: 'https://a-b.onrender.com' };
  globalThis.document = { getElementById: () => banner };
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('asleep'); });
  const { checkServer } = await import(join(root, 'scripts/serverBanner.js'));
  const pass = async seconds => {
    for (let i = 0; i < seconds; i++) {
      t.mock.timers.tick(1000);
      await new Promise(resolve => setImmediate(resolve));
    }
  };

  let finished = false;
  const done = checkServer().then(() => { finished = true; });
  await pass(85);
  assert.match(banner.textContent, /Waking up the server/);
  assert.equal(finished, false);
  await pass(10);
  await done;
  assert.match(banner.textContent, /not responding/);
});

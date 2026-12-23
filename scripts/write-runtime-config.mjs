// Vercel build step: node scripts/write-runtime-config.mjs
// Writes scripts/runtime-config.js with the API address from CASEIQ_API_URL.
import { writeFileSync } from 'node:fs';

const raw = (process.env.CASEIQ_API_URL || '').trim().replace(/\/+$/, '');

if (raw) {
  let url;
  try {
    url = new URL(raw);
  } catch {
    console.error('CASEIQ_API_URL is not a URL. Expected something like https://caseiq-api.onrender.com');
    process.exit(1);
  }
  const local = ['localhost', '127.0.0.1'].includes(url.hostname);
  if (url.protocol !== 'https:' && !local) {
    console.error('CASEIQ_API_URL must start with https://');
    process.exit(1);
  }
} else {
  // Still a valid build: the site explains what is missing instead of failing.
  console.warn('CASEIQ_API_URL is not set. The site will show a "not connected" message.');
}

const target = new URL('./runtime-config.js', import.meta.url);
writeFileSync(target, `window.CASEIQ_API_URL = ${JSON.stringify(raw)};\n`);
console.log(`Wrote scripts/runtime-config.js (API: ${raw || 'not set'})`);

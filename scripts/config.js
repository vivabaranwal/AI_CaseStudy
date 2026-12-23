/* config.js — Where the API lives.
   On Vercel, runtime-config.js sets window.CASEIQ_API_URL at build time. */

export const API_BASE_URL = (function () {
  if (window.CASEIQ_API_URL) {
    return String(window.CASEIQ_API_URL).replace(/\/+$/, '');
  }
  const host = window.location.hostname;
  if (host === 'localhost' || host === '127.0.0.1') {
    return 'http://127.0.0.1:8000';
  }
  return ''; // not configured; api.js explains this to the visitor
})();

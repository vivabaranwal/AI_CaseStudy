/* serverBanner.js — Wake the server on first load and say what is going on.
   A free Render service sleeps after 15 minutes without visitors
   and needs about a minute to start. */
import { getHealth, NOT_CONNECTED } from './api.js';
import { API_BASE_URL } from './config.js';

const SHOW_AFTER_MS = 1500;
const RETRY_MS = 5000;
const GIVE_UP_MS = 90 * 1000;

function show(message, kind = '') {
  const el = document.getElementById('server-banner');
  el.textContent = message;
  el.className = `server-banner ${kind}`;
  el.hidden = !message;
}

export async function checkServer() {
  if (!API_BASE_URL) return show(NOT_CONNECTED, 'error');

  const waking = setTimeout(
    () => show('Waking up the server. This takes about a minute after a quiet period.'), SHOW_AFTER_MS);
  const deadline = Date.now() + GIVE_UP_MS;

  while (Date.now() < deadline) {
    try {
      const health = await getHealth(10000);
      clearTimeout(waking);
      return show(health.ready ? '' : health.message, 'error');
    } catch {
      await new Promise(resolve => setTimeout(resolve, RETRY_MS));
    }
  }
  show('The server is not responding. Please reload the page later.', 'error');
}

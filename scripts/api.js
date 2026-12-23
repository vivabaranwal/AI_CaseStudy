/* api.js — All calls to the backend, with messages a visitor can act on. */
import { API_BASE_URL } from './config.js';

export const NOT_CONNECTED =
  'This site is not connected to its server yet. The site owner needs to set CASEIQ_API_URL and redeploy.';
const UNREACHABLE = 'The server could not be reached. It may be waking up — please try again in a minute.';

const POLL_MS = 2500;
const MAX_WAIT_MS = 15 * 60 * 1000;
const MAX_FAILED_POLLS = 8;

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

async function call(path, options = {}) {
  if (!API_BASE_URL) throw new ApiError(NOT_CONNECTED, 0);
  let response;
  try {
    response = await fetch(API_BASE_URL + path, options);
  } catch {
    throw new ApiError(UNREACHABLE, 0);
  }
  if (!response.ok) {
    let message = '';
    try { message = (await response.json()).detail; } catch { /* not JSON */ }
    if (typeof message !== 'string' || !message) {
      message = response.status === 413 ? 'The files are too large.'
        : response.status === 429 ? 'Too many requests. Please wait a minute and try again.'
        : UNREACHABLE;
    }
    throw new ApiError(message, response.status);
  }
  return response;
}

export async function getHealth(timeoutMs) {
  return (await call('/health', { signal: AbortSignal.timeout(timeoutMs) })).json();
}

/** Start a case study, then poll until it is done. Always resolves or throws. */
export async function generateCase(form, onProgress) {
  const { case_id: id } = await (await call('/generate-case', { method: 'POST', body: form })).json();
  const deadline = Date.now() + MAX_WAIT_MS;
  let failures = 0;

  while (Date.now() < deadline) {
    await sleep(POLL_MS);
    let state;
    try {
      state = await (await call(`/cases/${id}`)).json();
      failures = 0;
    } catch (error) {
      // A dropped connection is worth another try; "no longer exists" is not.
      if (error.status === 404 || ++failures >= MAX_FAILED_POLLS) throw error;
      continue;
    }
    if (state.status === 'done') return state;
    if (state.status === 'failed') throw new ApiError(state.error, 0);
    onProgress(state);
  }
  throw new ApiError('This is taking too long, so it was stopped. Please try again.', 0);
}

export async function exportPdf(caseId) {
  const response = await call('/export-pdf', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ case_id: caseId })
  });
  return response.blob();
}

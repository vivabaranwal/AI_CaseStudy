/* utils/download.js — Save a Blob or an object URL as a file. */
export const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

export function saveUrl(url, filename) {
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  saveUrl(url, filename);
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export function base64Url(data, type) {
  const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], { type }));
}

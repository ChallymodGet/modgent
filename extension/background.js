/*
 * The extension's service worker. It talks to the ModGent API (so the key
 * never enters the application page) and injects filler.js into the tab the
 * user is looking at, in every frame, when they ask it to fill.
 */
'use strict';

async function connection() {
  const { token, apiBase } = await chrome.storage.local.get(['token', 'apiBase']);
  return { token: token || null, apiBase: apiBase || null };
}

async function api(path, options = {}) {
  const { token, apiBase } = await connection();
  if (!apiBase) throw new Error('Not connected. Open ModGent, go to Profile, and click Connect extension.');
  const response = await fetch(`${apiBase}${path}`, {
    ...options,
    headers: { ...(options.headers || {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (response.status === 401) await chrome.storage.local.remove(['token']);
    throw new Error(body.detail || `ModGent answered ${response.status}.`);
  }
  return response;
}

function toBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id || !/^https?:/.test(tab.url || '')) throw new Error('Open a job application page first.');
  return tab;
}

/** Injects the filler into every frame of the tab, then runs `action` with `data` in each. */
async function runInTab(tabId, action, data) {
  const run = async (target) => {
    await chrome.scripting.executeScript({ target, files: ['filler.js'] });
    return chrome.scripting.executeScript({
      target,
      func: (name, payload) => (globalThis.ModGentFiller ? globalThis.ModGentFiller[name](payload) : null),
      args: [action, data],
    });
  };
  let results;
  try {
    // Every frame, so forms embedded from an applicant-tracking site are filled too.
    results = await run({ tabId, allFrames: true });
  } catch {
    // A frame from a site the extension can't access: fill the page itself.
    results = await run({ tabId, frameIds: [0] });
  }
  return results.map((frame) => frame.result).filter(Boolean);
}

async function fillData({ withCv }) {
  const data = await (await api('/extension/fill-data')).json();
  let cv = null;
  if (withCv && data.has_cv) {
    const buffer = await (await api('/extension/cv')).arrayBuffer();
    cv = { name: data.cv_filename, base64: toBase64(buffer) };
  }
  return { ...data, cv };
}

const handlers = {
  async status() {
    const { token, apiBase } = await connection();
    if (!apiBase) return { connected: false };
    try {
      await api('/extension/fill-data');
      return { connected: true, apiBase };
    } catch (error) {
      return { connected: false, apiBase, error: error.message, hadToken: Boolean(token) };
    }
  },

  async fill() {
    const tab = await activeTab();
    const data = await fillData({ withCv: true });
    const frames = await runInTab(tab.id, 'fill', data);
    const filled = frames.flatMap((frame) => frame.filled);
    const needsYou = frames.flatMap((frame) => frame.needsYou);
    // Counted for the site's usage stats: the host name and two numbers, never what was typed.
    api('/extension/activity', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ site: new URL(tab.url).hostname, filled: filled.length, needs_you: needsYou.length }),
    }).catch(() => {});
    return { filled, needsYou, hasCv: data.has_cv };
  },

  async harvest() {
    const tab = await activeTab();
    const data = await fillData({ withCv: false });
    const items = (await runInTab(tab.id, 'harvest', data)).flat();
    if (!items.length) return { saved: 0, found: 0 };
    const response = await api('/extension/learned-answers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
    });
    const { saved } = await response.json();
    return { saved, found: items.length };
  },
};

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  const handler = handlers[message && message.type];
  if (!handler) return false;
  handler()
    .then((result) => sendResponse({ ok: true, ...result }))
    .catch((error) => sendResponse({ ok: false, error: error.message || String(error) }));
  return true; // The answer comes asynchronously.
});

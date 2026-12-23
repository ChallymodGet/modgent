'use strict';

const DEFAULT_APP = 'https://modgent.vercel.app';
const $ = (id) => document.getElementById(id);

const send = (type) => chrome.runtime.sendMessage({ type });

function show(section) {
  for (const id of ['disconnected', 'connected']) $(id).hidden = id !== section;
}

function list(title, items) {
  if (!items.length) return '';
  const rows = items.slice(0, 30).map((item) => `<li>${escapeHtml(item)}</li>`).join('');
  return `<h2>${title}</h2><ul>${rows}</ul>`;
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

function result(html) {
  $('result').hidden = false;
  $('result').innerHTML = html;
}

async function busy(button, label, work) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = label;
  try {
    await work();
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function refresh() {
  const status = await send('status');
  if (status.connected) {
    $('status').textContent = 'Connected';
    $('status').className = 'status ok';
    show('connected');
  } else {
    $('status').textContent = 'Not connected';
    $('status').className = 'status';
    show('disconnected');
    if (status.error && status.hadToken) result(`<p class="error">${escapeHtml(status.error)}</p>`);
  }
  return status;
}

async function openApp() {
  const { apiBase } = await chrome.storage.local.get('apiBase');
  chrome.tabs.create({ url: apiBase || DEFAULT_APP });
}

$('fill').addEventListener('click', (event) =>
  busy(event.currentTarget, 'Filling…', async () => {
    const answer = await send('fill');
    if (!answer.ok) return result(`<p class="error">${escapeHtml(answer.error)}</p>`);
    const { filled, needsYou } = answer;
    if (!filled.length && !needsYou.length) {
      return result('<p class="hint">No form fields found on this page. If the form is further down or behind an Apply button, open it and try again.</p>');
    }
    result(
      `<p>Filled ${filled.length} field${filled.length === 1 ? '' : 's'}. Check them before you submit.</p>` +
        list('Needs you (outlined in purple)', needsYou) +
        list('Filled (outlined in green)', filled)
    );
  })
);

$('harvest').addEventListener('click', (event) =>
  busy(event.currentTarget, 'Saving…', async () => {
    const answer = await send('harvest');
    if (!answer.ok) return result(`<p class="error">${escapeHtml(answer.error)}</p>`);
    result(
      answer.saved
        ? `<p>Saved ${answer.saved} answer${answer.saved === 1 ? '' : 's'}. You'll find them under Remembered answers in ModGent.</p>`
        : '<p class="hint">No new answers to save. Answers are saved from fields the extension left blank and you filled in.</p>'
    );
  })
);

$('open-app').addEventListener('click', openApp);
$('open-app-footer').addEventListener('click', openApp);

refresh();

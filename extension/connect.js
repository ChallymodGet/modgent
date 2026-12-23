/*
 * Runs only on the ModGent site. The signed-in app posts the extension key
 * here (window.postMessage, same origin only); it's stored in the
 * extension, along with which ModGent server it belongs to.
 */
(function () {
  'use strict';
  const FROM_APP = 'modgent-app';
  const FROM_EXTENSION = 'modgent-extension';

  const reply = (type, extra = {}) =>
    window.postMessage({ source: FROM_EXTENSION, type, ...extra }, window.location.origin);

  window.addEventListener('message', async (event) => {
    // Only this page, on this origin, can talk to the extension.
    if (event.source !== window || event.origin !== window.location.origin) return;
    const message = event.data;
    if (!message || message.source !== FROM_APP) return;

    if (message.type === 'ping') {
      const { apiBase } = await chrome.storage.local.get('apiBase');
      reply('pong', { version: chrome.runtime.getManifest().version, connectedTo: apiBase || null });
    } else if (message.type === 'connect' && typeof message.token === 'string') {
      await chrome.storage.local.set({ token: message.token, apiBase: window.location.origin });
      reply('connected');
    } else if (message.type === 'disconnect') {
      const { apiBase } = await chrome.storage.local.get('apiBase');
      if (apiBase === window.location.origin) await chrome.storage.local.remove(['token', 'apiBase']);
      reply('disconnected');
    }
  });

  // Lets the app know the extension is installed without waiting for a ping.
  reply('ready');
})();

import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExtensionCard } from './ExtensionCard';

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

/** Plays extension/connect.js: answers the app's messages on this window. */
function fakeExtension() {
  const received: Array<Record<string, unknown>> = [];
  const listener = (event: MessageEvent) => {
    if (event.data?.source !== 'modgent-app') return;
    received.push(event.data);
    const reply = { ping: 'pong', connect: 'connected', disconnect: 'disconnected' }[event.data.type as string];
    // jsdom's postMessage leaves event.source null, so answer with a hand-made event.
    if (reply) window.dispatchEvent(new MessageEvent('message', { data: { source: 'modgent-extension', type: reply }, origin: window.location.origin, source: window }));
  };
  window.addEventListener('message', listener);
  return { received, remove: () => window.removeEventListener('message', listener) };
}

// jsdom's window.postMessage dispatches with source null; route the app's posts through a real-looking event.
function routePostMessage() {
  vi.spyOn(window, 'postMessage').mockImplementation((data: unknown) => {
    window.dispatchEvent(new MessageEvent('message', { data, origin: window.location.origin, source: window }));
  });
}

describe('ExtensionCard', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('connects an installed extension by handing it a new key', async () => {
    routePostMessage();
    const extension = fakeExtension();
    const fetchMock = vi.fn(async (url: string, init: RequestInit = {}) => {
      if (url === '/extension/token' && (init.method ?? 'GET') === 'GET') return json({ connected: false });
      if (url === '/extension/token' && init.method === 'POST') return json({ token: 'mgx_secret', created_at: '2026-12-23T10:00:00Z' }, 201);
      return json({}, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<ExtensionCard />);
    await userEvent.click(await screen.findByRole('button', { name: 'Connect extension' }));

    expect(await screen.findByText(/Connected\. Open a job application/)).toBeInTheDocument();
    expect(extension.received).toContainEqual({ source: 'modgent-app', type: 'connect', token: 'mgx_secret' });
    expect(screen.queryByText('Download the extension')).not.toBeInTheDocument();
    extension.remove();
  });

  it('offers the download and withdraws the key when no extension answers', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    routePostMessage();
    const fetchMock = vi.fn(async (_url: string, init: RequestInit = {}) => {
      if (init.method === 'POST') return json({ token: 'mgx_secret', created_at: 'x' }, 201);
      if (init.method === 'DELETE') return new Response(null, { status: 204 });
      return json({ connected: false });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<ExtensionCard />);
    await vi.advanceTimersByTimeAsync(3000); // the ping goes unanswered
    expect(await screen.findByRole('link', { name: /Download the extension/ })).toHaveAttribute('href', '/modgent-extension.zip');
    expect(screen.getByRole('button', { name: 'Connect extension' })).toBeDisabled();
    vi.useRealTimers();
  });
});

import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, Puzzle } from 'lucide-react';
import { apiRequest, errorMessage } from '../utils/api';
import { buttonClasses, Button } from './ui/Button';
import { FormCard } from './ui/Surface';

interface TokenStatus {
  connected: boolean;
  created_at?: string | null;
  last_used_at?: string | null;
}

// Must match extension/connect.js.
const FROM_APP = 'modgent-app';
const FROM_EXTENSION = 'modgent-extension';
const REPLY_MS = 2500;

/** Posts to the extension's script on this page and waits for its answer. */
function askExtension(message: Record<string, unknown>, expect: string): Promise<boolean> {
  return new Promise((resolve) => {
    const timer = window.setTimeout(() => done(false), REPLY_MS);
    function onMessage(event: MessageEvent) {
      if (event.source !== window || event.origin !== window.location.origin) return;
      if (event.data?.source === FROM_EXTENSION && event.data.type === expect) done(true);
    }
    function done(answered: boolean) {
      window.clearTimeout(timer);
      window.removeEventListener('message', onMessage);
      resolve(answered);
    }
    window.addEventListener('message', onMessage);
    window.postMessage({ source: FROM_APP, ...message }, window.location.origin);
  });
}

/** Installs and connects the browser extension that fills applications in the user's own browser. */
export function ExtensionCard() {
  const [installed, setInstalled] = useState<boolean | null>(null);
  const [status, setStatus] = useState<TokenStatus | null>(null);
  const [isWorking, setIsWorking] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const mounted = useRef(true);

  const detect = useCallback(async () => {
    const answered = await askExtension({ type: 'ping' }, 'pong');
    if (mounted.current) setInstalled(answered);
  }, []);

  useEffect(() => {
    mounted.current = true;
    detect();
    apiRequest<TokenStatus>('GET', '/extension/token').then(setStatus).catch(() => setStatus({ connected: false }));
    // connect.js also announces itself when the page loads.
    const onReady = (event: MessageEvent) => {
      if (event.source === window && event.data?.source === FROM_EXTENSION && event.data.type === 'ready') setInstalled(true);
    };
    window.addEventListener('message', onReady);
    return () => {
      mounted.current = false;
      window.removeEventListener('message', onReady);
    };
  }, [detect]);

  const connect = async () => {
    setIsWorking(true);
    setMessage(null);
    try {
      const { token, created_at } = await apiRequest<{ token: string; created_at: string }>('POST', '/extension/token');
      const answered = await askExtension({ type: 'connect', token }, 'connected');
      if (!answered) {
        // The key is useless without the extension; don't leave it active.
        await apiRequest('DELETE', '/extension/token');
        setInstalled(false);
        setMessage({ text: 'The extension didn\u2019t answer. Install it, reload this page, then connect again.', error: true });
        return;
      }
      setInstalled(true);
      setStatus({ connected: true, created_at });
      setMessage({ text: 'Connected. Open a job application and click the ModGent icon to fill it.' });
    } catch (err) {
      setMessage({ text: errorMessage(err, 'Could not connect the extension.'), error: true });
    } finally {
      setIsWorking(false);
    }
  };

  const disconnect = async () => {
    setIsWorking(true);
    setMessage(null);
    try {
      await apiRequest('DELETE', '/extension/token');
      await askExtension({ type: 'disconnect' }, 'disconnected');
      setStatus({ connected: false });
      setMessage({ text: 'Disconnected. The extension can no longer read your profile.' });
    } catch (err) {
      setMessage({ text: errorMessage(err, 'Could not disconnect the extension.'), error: true });
    } finally {
      setIsWorking(false);
    }
  };

  const lastUsed = status?.last_used_at ? new Date(status.last_used_at).toLocaleString() : null;

  return (
    <FormCard
      title="Browser extension"
      icon={<Puzzle size={15} strokeWidth={1.75} />}
      description="Fills job applications in your own browser from this profile: contact details, saved answers, remembered answers and your CV. It outlines what it couldn't answer and never submits. You check the form and click Submit."
    >
      {installed === false && (
        <div className="space-y-2 text-sm text-ink-soft">
          <a href="/modgent-extension.zip" download className={buttonClasses('secondary', 'md')}>
            <Download size={14} />
            Download the extension
          </a>
          <ol className="list-decimal space-y-1 pl-5 text-xs">
            <li>Unzip it into a folder you'll keep.</li>
            <li>
              In Chrome or Edge, open <code className="font-mono">chrome://extensions</code> (Edge: <code className="font-mono">edge://extensions</code>) and turn on
              Developer mode.
            </li>
            <li>Click Load unpacked and choose the folder.</li>
            <li>Reload this page, then click Connect extension.</li>
          </ol>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {status?.connected ? (
          <>
            <span className="text-sm text-ink-soft">
              Connected{lastUsed ? ` · last used ${lastUsed}` : ''}
            </span>
            <Button variant="ghost" size="sm" onClick={disconnect} isLoading={isWorking}>
              Disconnect
            </Button>
            {installed && (
              <Button variant="ghost" size="sm" onClick={connect} disabled={isWorking}>
                Reconnect
              </Button>
            )}
          </>
        ) : (
          <Button variant="primary" onClick={connect} isLoading={isWorking} disabled={installed === false}>
            Connect extension
          </Button>
        )}
        {installed === null && <span className="text-xs text-ink-faint">Looking for the extension…</span>}
      </div>
      {message && <p className={message.error ? 'text-sm text-danger' : 'text-sm text-ink-soft'}>{message.text}</p>}
    </FormCard>
  );
}

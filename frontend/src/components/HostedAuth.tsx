import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ClerkProvider, Show, SignIn, UserButton, useAuth } from '@clerk/react';
import { setTokenProvider } from '../utils/api';
import { LoadingState } from './ui/Surface';

const appearance = { variables: { colorPrimary: '#7C3AED' } };

/**
 * Hosted mode: everything inside needs a signed-in user. Signed-out visitors
 * see the sign-in card; signed-in users get the app, with every API call
 * carrying their session token.
 */
export function HostedAuth({ publishableKey, children }: { publishableKey: string; children: (account: ReactNode) => ReactNode }) {
  return (
    <ClerkProvider publishableKey={publishableKey} appearance={appearance} afterSignOutUrl="/">
      <Show when="signed-out">
        <div className="grid min-h-dvh place-items-center bg-canvas p-6">
          <div className="flex flex-col items-center gap-6">
            <img src="/Logos/Icon%20mark.svg" alt="" className="h-10 w-10" />
            <SignIn routing="hash" />
            <a href="/privacy.html" className="text-xs text-ink-faint underline hover:text-ink">
              Privacy
            </a>
          </div>
        </div>
      </Show>
      <Show when="signed-in">
        <SessionTokens>{children(<UserButton />)}</SessionTokens>
      </Show>
    </ClerkProvider>
  );
}

/** Hands the session token to the API client before any view starts fetching. */
function SessionTokens({ children }: { children: ReactNode }) {
  const { getToken } = useAuth();
  const latest = useRef(getToken);
  latest.current = getToken;
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setTokenProvider(() => latest.current());
    setReady(true);
    return () => setTokenProvider(null);
  }, []);

  return ready ? <>{children}</> : <div className="h-dvh bg-canvas p-6"><LoadingState /></div>;
}

import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { HostedAuth } from './HostedAuth';
import { apiRequest } from '../utils/api';

let signedIn = false;
const getToken = vi.fn(async () => 'session-token');

vi.mock('@clerk/react', () => ({
  ClerkProvider: ({ children }: { children: ReactNode }) => <>{children}</>,
  Show: ({ when, children }: { when: string; children: ReactNode }) =>
    (when === 'signed-in') === signedIn ? <>{children}</> : null,
  SignIn: () => <div>sign-in card</div>,
  UserButton: () => <button>account</button>,
  useAuth: () => ({ getToken }),
}));

function renderGate() {
  return render(
    <HostedAuth publishableKey="pk_test_x">
      {(account) => (
        <div>
          app {account}
        </div>
      )}
    </HostedAuth>
  );
}

describe('HostedAuth', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows only the sign-in card when signed out', () => {
    signedIn = false;
    renderGate();
    expect(screen.getByText('sign-in card')).toBeInTheDocument();
    expect(screen.queryByText(/app/)).not.toBeInTheDocument();
  });

  it('renders the app with the account menu and sends the session token', async () => {
    signedIn = true;
    const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    renderGate();
    expect(await screen.findByText(/app/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'account' })).toBeInTheDocument();

    await apiRequest('GET', '/jobs');
    const init = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer session-token');
  });
});

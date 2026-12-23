import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CompaniesCard } from './CompaniesCard';

const acme = { id: 1, provider: 'greenhouse', provider_label: 'Greenhouse', slug: 'acme', name: 'Acme', added_at: '2026-12-23T00:00:00Z' };

function stubApi(routes: Record<string, (init: RequestInit) => Response>) {
  const fetchMock = vi.fn(async (url: string, init: RequestInit = {}) => {
    const handler = routes[`${init.method ?? 'GET'} ${url}`];
    return handler ? handler(init) : new Response('{}', { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('CompaniesCard', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('lists followed companies and the sources a scan reads', async () => {
    stubApi({
      'GET /companies': () => json([acme]),
      'GET /discovery/sources': () => json({ boards: [{ key: 'greenhouse', label: 'Greenhouse' }], feeds: [{ key: 'remoteok', label: 'RemoteOK' }] }),
    });
    render(<CompaniesCard />);
    expect(await screen.findByText('Acme')).toBeInTheDocument();
    expect(screen.getByText('Greenhouse · acme')).toBeInTheDocument();
    expect(await screen.findByText(/Works with Greenhouse\. Every scan also searches RemoteOK/)).toBeInTheDocument();
  });

  it('adds a company from a link and reports its open jobs', async () => {
    const fetchMock = stubApi({
      'GET /companies': () => json([]),
      'GET /discovery/sources': () => json({ boards: [], feeds: [] }),
      'POST /companies': () => json({ ...acme, open_jobs: 12 }, 201),
    });
    render(<CompaniesCard />);
    await screen.findByText(/No companies yet/);

    await userEvent.type(screen.getByLabelText('Careers page link'), 'https://boards.greenhouse.io/acme');
    await userEvent.click(screen.getByRole('button', { name: /Add/ }));

    expect(await screen.findByText('Added Acme · 12 open jobs.')).toBeInTheDocument();
    expect(screen.getByText('Acme')).toBeInTheDocument();
    const post = fetchMock.mock.calls.find(([, init]) => (init as RequestInit)?.method === 'POST');
    expect(JSON.parse((post![1] as RequestInit).body as string)).toEqual({ url: 'https://boards.greenhouse.io/acme' });
  });

  it('shows why a link was refused, and removes a company', async () => {
    stubApi({
      'GET /companies': () => json([acme]),
      'GET /discovery/sources': () => json({ boards: [], feeds: [] }),
      'POST /companies': () => json({ detail: "That link isn't a careers page this app can read." }, 422),
      'DELETE /companies/1': () => new Response(null, { status: 204 }),
    });
    render(<CompaniesCard />);
    await screen.findByText('Acme');

    await userEvent.type(screen.getByLabelText('Careers page link'), 'https://example.com/jobs');
    await userEvent.click(screen.getByRole('button', { name: /Add/ }));
    expect(await screen.findByText("That link isn't a careers page this app can read.")).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Stop watching Acme' }));
    await waitFor(() => expect(screen.queryByText('Acme')).not.toBeInTheDocument());
  });
});

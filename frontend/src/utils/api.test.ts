import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiRequest, apiUpload, errorMessage, setTokenProvider } from './api';

describe('empty replies', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('resolves a 204 without parsing a body', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 204 })));
    await expect(apiRequest('DELETE', '/companies/1')).resolves.toBeUndefined();
  });
});

function mockFetch(ok: boolean, body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue({ ok, json: () => Promise.resolve(body) });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setTokenProvider(null);
});

describe('sign-in token', () => {
  it('is sent when a provider is registered, and not otherwise', async () => {
    const fetchMock = mockFetch(true, {});
    await apiRequest('GET', '/profile');
    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty('Authorization');

    setTokenProvider(async () => 'abc');
    await apiRequest('GET', '/profile');
    await apiUpload('/profile/cv', new File(['x'], 'cv.pdf'));
    expect(fetchMock.mock.calls[1][1].headers).toMatchObject({ Authorization: 'Bearer abc' });
    expect(fetchMock.mock.calls[2][1].headers).toMatchObject({ Authorization: 'Bearer abc' });
  });
});

describe('apiRequest', () => {
  it('sends JSON and query params to the same origin', async () => {
    const fetchMock = mockFetch(true, { ok: 1 });
    await expect(apiRequest('PATCH', '/jobs/1', { params: { status: 'Applied' }, body: { a: 1 } })).resolves.toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledWith('/jobs/1?status=Applied', expect.objectContaining({ method: 'PATCH', body: '{"a":1}' }));
  });

  it("throws the API's detail message on failure", async () => {
    mockFetch(false, { detail: 'Job not found' });
    await expect(apiRequest('GET', '/jobs/x')).rejects.toThrow('Job not found');
  });
});

describe('apiUpload', () => {
  it('posts the file as form data', async () => {
    const fetchMock = mockFetch(true, {});
    await apiUpload('/profile/cv', new File(['x'], 'cv.pdf'));
    const [, init] = fetchMock.mock.calls[0];
    expect(init.body).toBeInstanceOf(FormData);
  });

  it('falls back to a generic message', async () => {
    mockFetch(false, {});
    await expect(apiUpload('/profile/cv', new File(['x'], 'cv.pdf'))).rejects.toThrow('Upload failed');
  });
});

it('errorMessage reads Error objects and falls back otherwise', () => {
  expect(errorMessage(new Error('boom'))).toBe('boom');
  expect(errorMessage('nope', 'fallback')).toBe('fallback');
});

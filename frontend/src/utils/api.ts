// Same origin as the page, so it works from any device that can open the app.
// In dev, Vite forwards these paths to the API (vite.config.ts); in a build,
// FastAPI serves the page and the API together (src/api/main.py).

/**
 * Supplies the signed-in user's session token in hosted mode. The sign-in
 * provider registers it once; local mode never sets one.
 */
type TokenProvider = () => Promise<string | null>;
let tokenProvider: TokenProvider | null = null;

export function setTokenProvider(provider: TokenProvider | null) {
  tokenProvider = provider;
}

async function authHeaders(): Promise<Record<string, string>> {
  const token = tokenProvider ? await tokenProvider() : null;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

interface RequestOptions {
  body?: unknown;
  params?: Record<string, string>;
}

async function send<T>(url: string, init: RequestInit, fallbackError: string): Promise<T> {
  const response = await fetch(url, { ...init, headers: { ...(init.headers as Record<string, string>), ...(await authHeaders()) } });
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorData.detail || fallbackError);
  }
  // 204 No Content (a delete) has no body to parse.
  if (response.status === 204) return undefined as T;
  return response.json();
}

export function apiRequest<T = any>(method: string, endpoint: string, { body, params }: RequestOptions = {}): Promise<T> {
  const query = params ? `?${new URLSearchParams(params)}` : '';
  return send<T>(
    `${endpoint}${query}`,
    {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    },
    'API Request failed'
  );
}

export function apiUpload<T = any>(endpoint: string, file: File): Promise<T> {
  const formData = new FormData();
  formData.append('file', file);
  return send<T>(endpoint, { method: 'POST', body: formData }, 'Upload failed');
}

export function errorMessage(err: unknown, fallback = 'Something went wrong.') {
  return err instanceof Error && err.message ? err.message : fallback;
}

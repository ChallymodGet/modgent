// Same origin as the page, so it works from any device that can open the app.
// In dev, Vite forwards these paths to the API (vite.config.ts); in a build,
// FastAPI serves the page and the API together (src/api/main.py).

interface RequestOptions {
  body?: unknown;
  params?: Record<string, string>;
}

async function send<T>(url: string, init: RequestInit, fallbackError: string): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(errorData.detail || fallbackError);
  }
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

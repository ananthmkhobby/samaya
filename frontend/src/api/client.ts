// Same-origin API client. Session cookie is HttpOnly (never readable here); only the CSRF token is read from its cookie.
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public fieldErrors: Record<string, unknown> = {}) {
    super(message);
  }
}

function cookie(name: string): string | undefined {
  return document.cookie.split('; ').find((c) => c.startsWith(name + '='))?.split('=')[1];
}

async function csrf(): Promise<string> {
  let t = cookie('csrftoken');
  if (!t) {
    await fetch('/api/v1/auth/csrf/', {credentials: 'same-origin'});
    t = cookie('csrftoken');
  }
  return t ?? '';
}

export const newKey = () => crypto.randomUUID().replaceAll('-', '');

export async function api<T = unknown>(method: string, path: string, body?: unknown, opts: {key?: string} = {}): Promise<T> {
  const headers: Record<string, string> = {Accept: 'application/json'};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') {
    headers['X-CSRFToken'] = await csrf();
    headers['Idempotency-Key'] = opts.key ?? newKey();
  }
  const res = await fetch('/api/v1' + path, {method, headers, credentials: 'same-origin', body: body === undefined ? undefined : JSON.stringify(body)});
  if (res.status === 204) return undefined as T;
  let data: any = null;
  try { data = await res.json(); } catch { /* non-JSON error page */ }
  if (!res.ok) throw new ApiError(res.status, data?.code ?? 'error', data?.message ?? `Request failed (${res.status})`, data?.field_errors ?? {});
  return data as T;
}

export const get = <T,>(path: string) => api<T>('GET', path);
export const post = <T,>(path: string, body?: unknown, key?: string) => api<T>('POST', path, body ?? {}, {key});
export const put = <T,>(path: string, body: unknown) => api<T>('PUT', path, body);

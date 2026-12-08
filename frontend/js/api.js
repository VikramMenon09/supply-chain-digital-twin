// Fetch wrapper with typed errors. All calls are same-origin.
export class ApiError extends Error {
  constructor(status, detail, retryAfter) {
    super(typeof detail === 'string' ? detail : JSON.stringify(detail));
    this.status = status; this.detail = detail; this.retryAfter = retryAfter;
  }
  get kind() {
    if (this.status === 0) return 'down';
    if (this.status === 429) return 'rate';
    if (this.status === 422) return 'invalid';
    if (this.status === 404) return 'missing';
    return 'server';
  }
}

const listeners = new Set();
export const onConnection = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const emit = (up) => listeners.forEach((f) => f(up));

export async function api(path, opts = {}) {
  let res;
  try {
    res = await fetch(path, {
      method: opts.method || 'GET',
      headers: opts.body ? { 'content-type': 'application/json' } : undefined,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    emit(false);
    throw new ApiError(0, 'The server did not answer. It may have stopped.');
  }
  emit(true);
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = j.detail ?? j; } catch { /* keep statusText */ }
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg || JSON.stringify(d)).join('; ');
    throw new ApiError(res.status, detail, Number(res.headers.get('retry-after')) || null);
  }
  if (opts.raw) return res;
  return res.json();
}

// Plain-language message for any error
export function explain(e) {
  if (!(e instanceof ApiError)) return String(e && e.message || e);
  switch (e.kind) {
    case 'down': return 'Cannot reach the model server at this address. Check that ./run.sh is still running, then retry.';
    case 'rate': return `Too many runs. The server allows 30 shocks and saves per minute.${e.retryAfter ? ` Try again in ${e.retryAfter} s.` : ''}`;
    case 'missing': return `Not found: ${e.message}`;
    case 'invalid': return e.message;
    default: return `The server reported an error (${e.status}): ${e.message}`;
  }
}

export const get = (p, o) => api(p, o);
export const post = (p, body, o) => api(p, { method: 'POST', body, ...o });
export const put = (p, body) => api(p, { method: 'PUT', body });
export const del = (p) => api(p, { method: 'DELETE' });

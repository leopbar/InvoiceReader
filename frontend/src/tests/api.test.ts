import { describe, expect, it, vi } from 'vitest';
import { AxiosError } from 'axios';
import { getInvoiceDocument, getInvoices, login, logout, uploadInvoiceStreaming } from '../services/api';
import { getToken, onSessionEnd, startSession } from '../services/session';

const network = vi.hoisted(() => ({ adapter: (_config: any): Promise<any> => Promise.reject(new Error('no answer set')) }));
vi.mock('axios', async original => {
  const actual = await original<typeof import('axios')>();
  actual.default.defaults.adapter = config => network.adapter(config);
  return actual;
});

/** Answers the axios calls without a network. */
const server = (answer: (config: any) => { status: number; data?: unknown } | Error) => {
  const calls: any[] = [];
  network.adapter = async config => {
    calls.push(config);
    const reply = answer(config);
    if (reply instanceof Error) throw reply;
    const response: any = { data: reply.data, status: reply.status, statusText: '', headers: {}, config };
    if (reply.status >= 400) throw new AxiosError('failed', '', config, null, response);
    return response;
  };
  return calls;
};

const stream = (...chunks: (string | Uint8Array)[]) => new Response(new ReadableStream({
  start(controller) {
    chunks.forEach(c => controller.enqueue(typeof c === 'string' ? new TextEncoder().encode(c) : c));
    controller.close();
  },
}));

const upload = async (response: Response) => {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal('fetch', fetchMock);
  const steps: string[] = [], results: any[] = [], errors: string[] = [];
  await uploadInvoiceStreaming(new File(['x'], 'a.txt'), s => steps.push(s), r => results.push(r), e => errors.push(e));
  return { steps, results, errors, fetchMock };
};

describe('live upload', () => {
  it('reads events split anywhere, even inside an accented letter', async () => {
    const bytes = new TextEncoder().encode(
      ': keepalive\n\ndata: {"type":"progress","step":"reading"}\n\ndata: {"type":"result","data":{"name":"Ação"}}\n\n');
    const { steps, results } = await upload(stream(...Array.from(bytes, b => new Uint8Array([b]))));
    expect(steps).toEqual(['reading']);
    expect(results).toEqual([{ name: 'Ação' }]);
  });

  it('reads a last event without a line break after it', async () => {
    expect((await upload(stream('data: {"type":"result","data":1}'))).results).toEqual([1]);
  });

  it('reports errors sent in the stream and skips malformed lines', async () => {
    expect((await upload(stream('data: {broken\n', 'data: {"type":"error","message":"boom"}\n'))).errors).toEqual(['boom']);
  });

  it('sends the login token', async () => {
    startSession('abc');
    const { fetchMock } = await upload(stream(''));
    expect(fetchMock.mock.calls[0][0]).toBe('/api/upload/stream');
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer abc');
  });

  it('shows the server explanation when the upload is refused', async () => {
    const { errors } = await upload(new Response('{"detail":"Uploaded file is empty."}', { status: 400 }));
    expect(errors).toEqual(['Uploaded file is empty.']);
  });

  it('ends the session on 401', async () => {
    startSession('expired');
    await upload(new Response('{}', { status: 401 }));
    expect(getToken()).toBeNull();
  });
});

describe('session', () => {
  it('login stores the token and later calls send it', async () => {
    const calls = server(c => ({ status: 200, data: c.url === '/auth/login' ? { token: 't1', user: { email: 'a@b.c' } } : {} }));
    expect((await login('a@b.c', 'pw')).email).toBe('a@b.c');
    await getInvoices();
    expect(calls[1].headers.Authorization).toBe('Bearer t1');
  });

  it('a refused token signs out and tells the app', async () => {
    const ended = vi.fn();
    onSessionEnd(ended);
    startSession('old');
    server(() => ({ status: 401 }));
    await expect(getInvoices()).rejects.toThrow();
    expect(getToken()).toBeNull();
    expect(ended).toHaveBeenCalledOnce();
  });

  it('tells the app when another tab has signed out', async () => {
    const ended = vi.fn();
    onSessionEnd(ended);
    server(() => ({ status: 401 }));
    await expect(getInvoices()).rejects.toThrow();
    expect(ended).toHaveBeenCalledOnce();
  });

  it('a server error keeps the user signed in', async () => {
    startSession('good');
    server(() => ({ status: 500 }));
    await expect(getInvoices()).rejects.toThrow();
    expect(getToken()).toBe('good');
  });

  it('logout works with the server down', async () => {
    startSession('good');
    server(() => new Error('Network Error'));
    await logout();
    expect(getToken()).toBeNull();
  });
});

it('document links point to the API', async () => {
  server(() => ({ status: 200, data: { original_url: '/documents/1/o.pdf?s=1', pages: [{ url: '/documents/1/p.png' }, { url: null }] } }));
  const view = await getInvoiceDocument('1');
  expect(view.original_url).toBe('/api/documents/1/o.pdf?s=1');
  expect(view.pages.map(p => p.url)).toEqual(['/api/documents/1/p.png', null]);
});

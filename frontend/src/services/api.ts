import axios from 'axios';
import { endSession, getToken, startSession } from './session';

// By default the API is on the same site: nginx forwards /api to the backend.
const API_URL = import.meta.env.VITE_API_URL || '/api';

export interface Invoice {
  supplier: any;
  invoice_info: any;
  bill_to: any;
  ship_to: any;
  line_items: any[];
  totals: any;
  notes?: string;
  metadata?: any;
}

// Create base instance
const apiClient = axios.create({
  baseURL: API_URL,
});

// Intercept requests to add the auth token dynamically
apiClient.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Back to the login screen when the session has expired, was revoked, or ended in another tab
apiClient.interceptors.response.use(undefined, (error) => {
  if (error.response?.status === 401) endSession();
  return Promise.reject(error);
});

export interface User {
  id: string;
  email: string;
  role: 'admin' | 'user';
  created_at: string;
}

export const login = async (email: string, password: string): Promise<User> => {
  const response = await apiClient.post('/auth/login', { email, password });
  startSession(response.data.token);
  return response.data.user;
};

export const logout = async () => {
  await apiClient.post('/auth/logout').catch(() => {}); // sign out here even if the server is unreachable
  endSession();
};

export const uploadInvoice = async (file: File) => {
  const formData = new FormData();
  formData.append('file', file);
  
  const response = await apiClient.post('/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    }
  });
  return response.data;
};

export const uploadInvoiceStreaming = async (
  file: File,
  onStep: (step: string, detail: string) => void,
  onResult: (result: any) => void,
  onError: (message: string) => void
): Promise<void> => {
  // Get auth token manually since we're using fetch, not axios
  const token = getToken();

  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_URL}/upload/stream`, {
    method: 'POST',
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: formData
  });

  if (response.status === 401) endSession();
  if (!response.ok) {
    const body = await response.json().catch(() => null); // nginx answers with HTML
    onError(typeof body?.detail === 'string' ? body.detail : `Upload failed (${response.status})`);
    return;
  }

  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();

    buffer += decoder.decode(value, { stream: !done });
    const lines = buffer.split('\n');
    buffer = done ? '' : lines.pop() ?? ''; // Keep the last incomplete line in the buffer

    for (const line of lines) {
      if (line.startsWith('data: ')) {
        try {
          const payload = JSON.parse(line.slice(6));
          if (payload.type === 'progress') {
            onStep(payload.step, payload.detail ?? '');
          } else if (payload.type === 'result') {
            onResult(payload.data);
          } else if (payload.type === 'error') {
            onError(payload.message ?? 'Unknown error');
          }
        } catch {
          // Ignore malformed SSE lines
        }
      }
    }
    if (done) break;
  }
};

export const saveInvoice = async (data: Invoice) => {
  const response = await apiClient.post('/save', { data });
  return response.data;
};

export const getInvoices = async () => {
  const response = await apiClient.get('/invoices');
  return response.data;
};

export const getInvoiceById = async (id: string) => {
  const response = await apiClient.get(`/invoices/${id}`);
  return response.data;
};

export const deleteInvoices = async (invoiceIds: string[]) => {
  const response = await apiClient.post('/invoices/delete', { invoice_ids: invoiceIds });
  return response.data;
};

export const getUsers = async (): Promise<User[]> => {
  const response = await apiClient.get('/users');
  return response.data;
};

export const createUser = async (email: string, password: string, role: string) => {
  const response = await apiClient.post('/users', { email, password, role });
  return response.data;
};

export const deleteUser = async (userId: string) => {
  const response = await apiClient.delete(`/users/${userId}`);
  return response.data;
};

export const getMe = async (): Promise<User> => {
  const response = await apiClient.get('/me');
  return response.data;
};

// ─── Original document for the side-by-side review screen ───────────────────
export interface DocumentPage {
  url: string | null;
  width: number;
  height: number;
}

export interface DocumentView {
  document_id: string;
  kind: 'pages' | 'text';
  file_type: string;
  filename: string;
  pages: DocumentPage[];
  text: string | null;
  original_url: string | null;
}

export const getInvoiceDocument = async (invoiceId: string): Promise<DocumentView> => {
  const response = await apiClient.get(`/invoices/${invoiceId}/document`);
  const view: DocumentView = response.data;
  const absolute = (link: string | null) => link && `${API_URL}${link}`; // links are relative to the API
  return {
    ...view,
    original_url: absolute(view.original_url),
    pages: view.pages.map(p => ({ ...p, url: absolute(p.url) })),
  };
};

// ─── Admin: LLM settings ─────────────────────────────────────────────────────
export interface LLMModelOption {
  id: string;
  label: string;
  description: string;
}

export interface LLMSettings {
  model: string;
  effort: string;
  fallback_model: string | null;
  api_key_set: boolean;
  api_key_hint: string | null;
  api_key_source: 'database' | 'environment' | 'none';
}

export interface LLMSettingsResponse {
  settings: LLMSettings;
  models: LLMModelOption[];
  effort_levels: string[];
}

export const getLLMSettings = async (): Promise<LLMSettingsResponse> => {
  const response = await apiClient.get('/admin/llm-settings');
  return response.data;
};

export const updateLLMSettings = async (body: {
  model: string;
  effort: string;
  fallback_model: string | null;
  api_key?: string;
  clear_api_key?: boolean;
}): Promise<{ settings: LLMSettings }> => {
  const response = await apiClient.put('/admin/llm-settings', body);
  return response.data;
};

export const testLLMKey = async (body: { api_key?: string; model?: string }) => {
  const response = await apiClient.post('/admin/llm-settings/test', body);
  return response.data as { ok: boolean; model: string; display_name: string };
};

import type {
  AdminAccount,
  AdminChatMessage,
  AdminChatRoom,
  AdminId,
  AnalysisResult,
  AnalystChatMessage,
  AnalystChatResponse,
  BotSupportResponse,
  CommunityChatMessage,
  CreatedAppealItem,
  EvaluationReport,
  IncidentCard,
  LLMProvider,
  LLMSettingsPublic,
  OfficialMemoResponse,
  ReporterEntry,
} from './types';

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase();
  const maxAttempts = method === 'GET' ? 4 : 1;
  const timeoutsMs = [6500, 10000, 14000, 18000];
  let lastErr: unknown = null;

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    const controller = method === 'GET' ? new AbortController() : null;
    const timeoutMs = timeoutsMs[Math.min(attempt - 1, timeoutsMs.length - 1)];
    const timer = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null;
    const reqUrl =
      method === 'GET' && attempt > 1
        ? `${url}${url.includes('?') ? '&' : '?'}_r=${attempt}_${Date.now()}`
        : url;
    try {
      const resp = await fetch(reqUrl, {
        ...init,
        cache: method === 'GET' ? 'no-store' : init?.cache,
        signal: controller ? controller.signal : init?.signal,
      });
      if (timer) window.clearTimeout(timer);

      if (!resp.ok) {
        if (method === 'GET' && attempt < maxAttempts && [502, 503, 504].includes(resp.status)) {
          await new Promise((r) => window.setTimeout(r, attempt * 500));
          continue;
        }
        let msg = `Ошибка сервера (${resp.status})`;
        try {
          const err = await resp.json();
          if (err?.detail) msg = String(err.detail);
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      return (await resp.json()) as T;
    } catch (err) {
      if (timer) window.clearTimeout(timer);
      lastErr = err;
      const isHttpError = err instanceof Error && err.message.startsWith('Ошибка сервера');
      if (attempt < maxAttempts && !isHttpError) {
        await new Promise((r) => window.setTimeout(r, attempt * 450));
        continue;
      }
      throw err;
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error('Нет ответа от сервера');
}

export const api = {
  getAnalysis: () => jsonRequest<AnalysisResult>('/api/analysis'),

  getPulseVersion: () =>
    jsonRequest<{ version: string; total_appeals: number; admin_chat_revision?: number }>(
      '/api/pulse-version',
    ),

  analyzePreset: (preset: 'chgu_v2' | 'demo' | 'holdout' | 'holdout_cp1251', useLlm: boolean) =>
    jsonRequest<AnalysisResult>(`/api/analyze/preset/${preset}?use_llm=${useLlm}`, {
      method: 'POST',
    }),

  uploadCsv: async (appealsFile: File, departmentsFile: File | null, useLlm: boolean) => {
    const fd = new FormData();
    fd.append('appeals_file', appealsFile);
    if (departmentsFile) fd.append('departments_file', departmentsFile);
    fd.append('use_llm', String(useLlm));
    return jsonRequest<AnalysisResult>('/api/analyze/upload', {
      method: 'POST',
      body: fd,
    });
  },

  submitLiveAppeal: (text: string, building?: string, room?: string, channel = 'web') =>
    jsonRequest<{
      appeal: AnalysisResult['appeals'][number];
      matched_incident: IncidentCard | null;
      status_notice?: string;
      created_new_incident: boolean;
      match_score: number;
      split_count?: number;
      items?: CreatedAppealItem[];
    }>('/api/appeals/live', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text,
        building: building || null,
        room: room || null,
        channel,
      }),
    }),

  updateIncident: (
    incidentId: string,
    body: {
      status?: IncidentCard['status'];
      department?: string;
      operator_note?: string;
      resolution_eta?: string;
      public_status_message?: string;
      updated_by?: string;
    },
  ) =>
    jsonRequest<IncidentCard>(`/api/incidents/${encodeURIComponent(incidentId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  enrichIncident: (incidentId: string) =>
    jsonRequest<IncidentCard>(`/api/incidents/${encodeURIComponent(incidentId)}/enrich`, {
      method: 'POST',
    }),

  runIncidentTribunal: (incidentId: string) =>
    jsonRequest<IncidentCard>(`/api/incidents/${encodeURIComponent(incidentId)}/tribunal`, {
      method: 'POST',
    }),

  enrichTopIncidents: (limit = 8) =>
    jsonRequest<AnalysisResult>(`/api/analysis/enrich?limit=${limit}`, {
      method: 'POST',
    }),

  runDeepCausalLink: () =>
    jsonRequest<{
      result: AnalysisResult;
      links_applied: number;
      applied_links: Array<{ source_id: string; target_id: string; reason_ru: string }>;
      provider_used: string;
      latency_ms: number;
    }>('/api/analysis/deep-link', { method: 'POST' }),

  askAnalyst: (question: string, history: AnalystChatMessage[]) =>
    jsonRequest<AnalystChatResponse>('/api/analyst/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, history }),
    }),

  botSupport: (
    message: string,
    history: AnalystChatMessage[],
    channel = 'miniapp',
    userName?: string,
  ) =>
    jsonRequest<BotSupportResponse>('/api/bot/support', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message,
        history,
        channel,
        user_name: userName || null,
      }),
    }),

  confirmMeToo: (incidentId: string) =>
    jsonRequest<IncidentCard>(`/api/incidents/${encodeURIComponent(incidentId)}/me-too`, {
      method: 'POST',
    }),

  detachAppeal: (incidentId: string, appealId: string) =>
    jsonRequest<AnalysisResult>('/api/incidents/detach', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ incident_id: incidentId, appeal_id: appealId }),
    }),

  mergeIncidents: (sourceIncidentId: string, targetIncidentId: string) =>
    jsonRequest<AnalysisResult>('/api/incidents/merge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_incident_id: sourceIncidentId,
        target_incident_id: targetIncidentId,
      }),
    }),

  getSettings: () => jsonRequest<LLMSettingsPublic>('/api/settings'),

  updateSettings: (payload: Partial<LLMSettingsPublic>) =>
    jsonRequest<LLMSettingsPublic>('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  testConnection: (provider: LLMProvider) =>
    jsonRequest<{
      ok: boolean;
      provider: string;
      latency_ms?: number;
      message: string;
      active_model?: string;
      models?: string[];
    }>(`/api/settings/test?provider=${encodeURIComponent(provider)}`, { method: 'POST' }),

  runEvaluation: (dataset: 'new_100' | 'all' | 'holdout' | 'demo') =>
    jsonRequest<EvaluationReport>(`/api/evaluate?dataset=${dataset}`, {
      method: 'POST',
    }),

  adminLogin: (password: string) =>
    jsonRequest<{ ok: boolean } & AdminAccount>('/api/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    }),

  getAdminChat: (limit = 150, room: 'all' | AdminChatRoom = 'all') =>
    jsonRequest<{
      messages: AdminChatMessage[];
      revision: number;
      count: number;
      counts?: { general: number; dm: number; total: number };
    }>(`/api/admin/chat?limit=${limit}&room=${room}`),

  postAdminChat: (
    sender: AdminId,
    text: string,
    source: 'web' | 'admin_miniapp' | 'admin_bot' = 'web',
    incidentId?: string | null,
    room: AdminChatRoom = 'general',
  ) =>
    jsonRequest<AdminChatMessage>('/api/admin/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        room,
        sender,
        text,
        source,
        incident_id: incidentId || null,
      }),
    }),

  getAdminReporters: () =>
    jsonRequest<{ reporters: Record<string, ReporterEntry[]> }>('/api/admin/reporters'),

  verifyIncident: (incidentId: string, ok: boolean, reporterName?: string) =>
    jsonRequest<IncidentCard>(`/api/incidents/${encodeURIComponent(incidentId)}/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ok, reporter_name: reporterName || 'Пользователь сайта' }),
    }),

  generateOfficialMemo: (incidentId: string) =>
    jsonRequest<OfficialMemoResponse>(`/api/incidents/${encodeURIComponent(incidentId)}/memo`, {
      method: 'POST',
    }),

  getCommunityChat: (limit = 100) =>
    jsonRequest<{ messages: CommunityChatMessage[]; revision: number; count: number }>(
      `/api/community/chat?limit=${limit}`,
    ),

  postCommunityChat: (authorName: string, text: string, incidentId?: string | null) =>
    jsonRequest<CommunityChatMessage>('/api/community/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        author_name: authorName || 'Студент',
        text,
        incident_id: incidentId || null,
      }),
    }),
};

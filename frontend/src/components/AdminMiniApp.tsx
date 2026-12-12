import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  FileText,
  Loader2,
  Lock,
  LogOut,
  MessageSquare,
  RefreshCw,
  Search,
  UserCheck,
  Wrench,
} from 'lucide-react';
import { api } from '../api';
import type {
  AdminAccount,
  AdminId,
  AnalysisResult,
  IncidentCard,
  IncidentStatus,
  ReporterEntry,
} from '../types';
import { AdminChatPanel } from './AdminChatPanel';

const STORAGE_KEY = 'unipulse_admin_miniapp_acc_v1';

type Tab = 'tasks' | 'resolved' | 'chat';
type Filter = 'all' | 'mine' | 'in_progress' | 'open';
type AdminSort = 'newest' | 'priority' | 'count';

const STATUS_META: Record<IncidentStatus, { label: string; dot: string }> = {
  new: { label: 'На проверке', dot: 'bg-ink-400' },
  confirmed: { label: 'Подтверждена', dot: 'bg-signal-500' },
  routed: { label: 'Передана', dot: 'bg-ink-700' },
  in_progress: { label: 'Решается', dot: 'bg-signal-warn' },
  resolved: { label: 'Решена', dot: 'bg-signal-500' },
  rejected: { label: 'Отклонена', dot: 'bg-paper-300' },
};

function computeClockEta(hours: number): string {
  const d = new Date(Date.now() + hours * 3600 * 1000);
  const rem = d.getMinutes() % 5;
  if (rem !== 0) d.setMinutes(d.getMinutes() + (5 - rem));
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function loadAccount(): AdminAccount | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const p = JSON.parse(raw) as Partial<AdminAccount>;
    if (p.admin_id === '111' || p.admin_id === '222') {
      return { admin_id: p.admin_id, name: p.admin_id, label: p.label || `Кабинет ${p.admin_id}` };
    }
  } catch {
    // ignore
  }
  return null;
}

export const AdminMiniApp: React.FC = () => {
  const [account, setAccount] = useState<AdminAccount | null>(loadAccount);
  const [password, setPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [tab, setTab] = useState<Tab>('tasks');
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const [sortBy, setSortBy] = useState<AdminSort>('newest');
  const [search, setSearch] = useState('');
  const [etaDrafts, setEtaDrafts] = useState<Record<string, string>>({});
  const [msgDrafts, setMsgDrafts] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);

  const [chatCount, setChatCount] = useState(0);
  const [seenChatCount, setSeenChatCount] = useState(0);
  const [reportersMap, setReportersMap] = useState<Record<string, ReporterEntry[]>>({});
  const [openReporters, setOpenReporters] = useState<Record<string, boolean>>({});
  const versionRef = useRef<string | null>(null);

  const adminId: AdminId | null = account?.admin_id ?? null;

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((c) => (c === msg ? null : c)), 3500);
  };

  const loadAnalysis = async (silent = false) => {
    try {
      const [res, repRes] = await Promise.all([api.getAnalysis(), api.getAdminReporters()]);
      setData(res);
      setReportersMap(repRes.reporters || {});
    } catch {
      if (!silent) showToast('Нет связи с сервером UniPulse');
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    if (!adminId) return;
    loadAnalysis(false);
    const poll = window.setInterval(async () => {
      if (document.visibilityState !== 'visible') return;
      try {
        const pv = await api.getPulseVersion();
        if (versionRef.current === null) {
          versionRef.current = pv.version;
        } else if (pv.version !== versionRef.current) {
          versionRef.current = pv.version;
          await loadAnalysis(true);
        }
        const chat = await api.getAdminChat(100);
        setChatCount(chat.count);
        if (tab === 'chat') setSeenChatCount(chat.count);
      } catch {
        // ignore
      }
    }, 3000);
    return () => window.clearInterval(poll);
  }, [adminId, tab]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password.trim() || authBusy) return;
    setAuthBusy(true);
    setAuthError(null);
    try {
      const res = await api.adminLogin(password);
      const next: AdminAccount = { admin_id: res.admin_id, name: res.name, label: res.label };
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore
      }
      setAccount(next);
      setPassword('');
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Неверный пароль');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = () => {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
    setAccount(null);
    setPassword('');
    setAuthError(null);
  };

  const incidents = data?.incidents ?? [];
  const departments = data?.departments ?? [];

  const counts = useMemo(() => {
    let open = 0;
    let inProgress = 0;
    let resolved = 0;
    let mine = 0;
    for (const c of incidents) {
      if (adminId && c.updated_by === adminId) mine += 1;
      if (c.status === 'in_progress') inProgress += 1;
      else if (c.status === 'resolved') resolved += 1;
      else if (c.status !== 'rejected') open += 1;
    }
    return { open, inProgress, resolved, mine };
  }, [incidents, adminId]);

  const activeCount = useMemo(
    () => incidents.filter((c) => c.status !== 'resolved').length,
    [incidents],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return incidents
      .filter((c) => {
        if (tab === 'resolved') {
          if (c.status !== 'resolved') return false;
        } else {
          if (c.status === 'resolved') return false;
          if (filter === 'mine' && c.updated_by !== adminId) return false;
          if (filter === 'in_progress' && c.status !== 'in_progress') return false;
          if (
            filter === 'open' &&
            (c.status === 'in_progress' || c.status === 'rejected')
          ) {
            return false;
          }
        }
        if (!q) return true;
        return `${c.incident_id} ${c.title} ${c.department} ${c.building || ''} ${c.room || ''}`
          .toLowerCase()
          .includes(q);
      })
      .sort((a, b) => {
        if (sortBy === 'newest') {
          const la = a.is_live_updated ? 1 : 0;
          const lb = b.is_live_updated ? 1 : 0;
          if (la !== lb) return lb - la;
          const ta = a.updated_at || a.date_last;
          const tb = b.updated_at || b.date_last;
          if (ta !== tb) return tb.localeCompare(ta);
          return b.priority_score - a.priority_score;
        }
        if (sortBy === 'count') {
          return b.appeals_count - a.appeals_count || b.priority_score - a.priority_score;
        }
        const rank = (s: IncidentStatus) =>
          s === 'in_progress' ? 3 : s === 'resolved' ? 0 : s === 'rejected' ? -1 : 2;
        const diff = rank(b.status) - rank(a.status);
        if (diff !== 0) return diff;
        return b.priority_score - a.priority_score;
      });
  }, [incidents, tab, filter, sortBy, search, adminId]);

  const updateStatus = async (
    card: IncidentCard,
    nextStatus: 'in_progress' | 'resolved',
    forcedEta?: string,
  ) => {
    setBusyId(card.incident_id);
    try {
      const eta =
        forcedEta !== undefined
          ? forcedEta
          : (etaDrafts[card.incident_id] ?? card.resolution_eta ?? '').trim();
      const customMsg = (msgDrafts[card.incident_id] ?? card.public_status_message ?? '').trim();
      const updated = await api.updateIncident(card.incident_id, {
        status: nextStatus,
        resolution_eta: nextStatus === 'in_progress' ? eta : card.resolution_eta || '',
        public_status_message: customMsg,
        updated_by: adminId || undefined,
      });
      setData((prev) =>
        prev
          ? {
              ...prev,
              incidents: prev.incidents.map((c) =>
                c.incident_id === card.incident_id ? updated : c,
              ),
            }
          : prev,
      );
      showToast(
        nextStatus === 'in_progress'
          ? `${card.incident_id}: Решается${eta ? ` (до ${eta})` : ''}`
          : `${card.incident_id}: Решена`,
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Ошибка обновления');
    } finally {
      setBusyId(null);
    }
  };

  const updateDepartment = async (card: IncidentCard, department: string) => {
    setBusyId(card.incident_id);
    try {
      const updated = await api.updateIncident(card.incident_id, {
        department,
        updated_by: adminId || undefined,
      });
      setData((prev) =>
        prev
          ? {
              ...prev,
              incidents: prev.incidents.map((c) =>
                c.incident_id === card.incident_id ? updated : c,
              ),
            }
          : prev,
      );
      showToast(`Служба ${card.incident_id} обновлена`);
    } finally {
      setBusyId(null);
    }
  };

  const unreadChat = tab === 'chat' ? 0 : Math.max(0, chatCount - seenChatCount);

  if (!account || !adminId) {
    return (
      <div className="flex min-h-screen flex-col justify-center overflow-x-clip bg-paper-50 px-4 py-8 text-ink-900">
        <div className="mx-auto w-full max-w-sm overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="border-b border-paper-200 px-5 py-4">
            <div className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink-950 text-teal-300">
                <Lock className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <h1 className="font-display text-base font-bold text-ink-950">
                  UniPulse · Админ Mini App
                </h1>
                <p className="text-xs text-ink-500">Кабинет службы (111 / 222) и чат</p>
              </div>
            </div>
          </div>

          <form onSubmit={handleLogin} className="space-y-4 p-5">
            <div>
              <label
                htmlFor="miniapp-admin-pw"
                className="block text-xs font-medium text-ink-700"
              >
                Пароль кабинета
              </label>
              <input
                id="miniapp-admin-pw"
                type="password"
                autoComplete="current-password"
                autoFocus
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (authError) setAuthError(null);
                }}
                placeholder="Введите пароль"
                className="mt-1.5 w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2.5 text-sm text-ink-950 focus:border-ink-900 focus:bg-white focus:outline-none"
              />
            </div>

            {authError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
                {authError}
              </div>
            )}

            <button
              type="submit"
              disabled={authBusy || !password.trim()}
              className="flex min-h-[40px] w-full items-center justify-center gap-1.5 rounded-lg bg-ink-950 px-4 py-2 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-50"
            >
              {authBusy ? (
                <Loader2 className="h-4 w-4 animate-spin text-teal-300" />
              ) : (
                <Lock className="h-3.5 w-3.5 text-teal-300" />
              )}
              Войти в кабинет
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen overflow-x-clip bg-paper-50 pb-20 text-ink-900">
      <header className="sticky top-0 z-30 border-b border-paper-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-13 max-w-2xl items-center justify-between gap-2 px-3 py-2">
          <div className="flex min-w-0 items-center gap-2">
            <svg viewBox="0 0 28 28" className="h-6 w-6 shrink-0" aria-hidden="true">
              <rect width="28" height="28" rx="6" fill="#071A20" />
              <polyline
                points="4,15 9,15 11.5,8 15,20 18,12 20,15 24,15"
                fill="none"
                stroke="#4FD1C5"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="font-display text-sm font-bold text-ink-950">UniPulse</span>
              <span className="inline-flex items-center gap-1 rounded bg-ink-950 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    adminId === '111' ? 'bg-teal-300' : 'bg-amber-300'
                  }`}
                />
                {adminId}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => loadAnalysis(true)}
              aria-label="Обновить"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-paper-200 bg-white text-ink-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-paper-200 bg-paper-50 px-2.5 text-xs font-medium text-ink-800"
            >
              <LogOut className="h-3.5 w-3.5" />
              Выйти
            </button>
          </div>
        </div>
      </header>

      {toast && (
        <div className="fixed left-1/2 top-14 z-50 w-[92%] max-w-sm -translate-x-1/2 rounded-lg bg-ink-950 px-3.5 py-2 text-xs font-medium text-white shadow-lg">
          {toast}
        </div>
      )}

      <main className="mx-auto max-w-2xl space-y-3 px-3 pt-3">
        {tab === 'chat' ? (
          <AdminChatPanel
            adminId={adminId}
            source="admin_miniapp"
            incidents={incidents}
            onJumpToIncident={(incId) => {
              setSearch(incId);
              setFilter('all');
              setTab('tasks');
            }}
            onMessagesLoaded={(msgs) => {
              setChatCount(msgs.length);
              setSeenChatCount(msgs.length);
            }}
          />
        ) : loading ? (
          <div className="flex items-center justify-center gap-2 rounded-xl border border-paper-200 bg-white p-10 text-xs text-ink-500">
            <Loader2 className="h-4 w-4 animate-spin text-signal-500" />
            Загружаем задачи служб...
          </div>
        ) : (
          <>
            <div className="grid grid-cols-3 divide-x divide-paper-200 overflow-hidden rounded-xl border border-paper-200 bg-white">
              <button
                type="button"
                onClick={() => {
                  setTab('tasks');
                  setFilter('open');
                }}
                className="p-3 text-left"
              >
                <div className="font-display text-lg font-bold tabular-nums text-ink-950">
                  {counts.open}
                </div>
                <div className="text-[11px] text-ink-500">Ожидают</div>
              </button>
              <button
                type="button"
                onClick={() => {
                  setTab('tasks');
                  setFilter('in_progress');
                }}
                className="bg-paper-50/70 p-3 text-left"
              >
                <div className="font-display text-lg font-bold tabular-nums text-signal-warn">
                  {counts.inProgress}
                </div>
                <div className="text-[11px] text-ink-600">Решаются</div>
              </button>
              <button
                type="button"
                onClick={() => setTab('resolved')}
                className={`p-3 text-left ${tab === 'resolved' ? 'bg-signal-50/70' : ''}`}
              >
                <div className="font-display text-lg font-bold tabular-nums text-signal-600">
                  {counts.resolved}
                </div>
                <div className="text-[11px] text-ink-500">Решены →</div>
              </button>
            </div>

            <div className="space-y-2 rounded-xl border border-paper-200 bg-white p-2.5">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-400" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Поиск по INC, аудитории или службе..."
                  className="w-full rounded-lg border border-paper-200 bg-paper-50 py-1.5 pl-8 pr-3 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                />
              </div>

              {tab === 'resolved' ? (
                <div className="flex items-center gap-1.5 rounded-lg border border-signal-200 bg-signal-50 px-2.5 py-1.5 text-[11px] font-medium text-signal-700">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  Архив решённых ({counts.resolved}) · скрыты с сайта
                </div>
              ) : (
                <div className="flex flex-wrap gap-1 text-[11px]">
                  {(
                    [
                      ['all', `Активные (${activeCount})`],
                      ['mine', `Мои (${counts.mine})`],
                      ['in_progress', `Решаются (${counts.inProgress})`],
                      ['open', `Ожидают (${counts.open})`],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setFilter(id)}
                      className={`rounded-md px-2 py-1 font-medium transition ${
                        filter === id
                          ? 'bg-ink-950 text-white'
                          : 'border border-paper-200 bg-paper-50 text-ink-700'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
              <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[11px]">
                <span className="mr-0.5 text-[10px] text-ink-400">Сортировка:</span>
                {(
                  [
                    ['newest', 'Новые'],
                    ['priority', 'По важности'],
                    ['count', 'По кол-ву'],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setSortBy(id)}
                    className={`rounded-md px-2 py-0.5 font-medium transition ${
                      sortBy === id
                        ? 'bg-ink-950 text-white'
                        : 'border border-paper-200 bg-paper-50 text-ink-700'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-2.5">
              {filtered.length === 0 && (
                <div className="rounded-xl border border-paper-200 bg-white p-8 text-center text-xs text-ink-500">
                  {tab === 'resolved'
                    ? 'Решённых задач пока нет. Отмеченные «Решена» появятся здесь и исчезнут с сайта.'
                    : 'По выбранным фильтрам активных задач нет.'}
                </div>
              )}
              {filtered.map((card) => {
                const st = STATUS_META[card.status] || STATUS_META.new;
                const isBusy = busyId === card.incident_id;
                const etaVal = etaDrafts[card.incident_id] ?? card.resolution_eta ?? '';
                const msgVal = msgDrafts[card.incident_id] ?? card.public_status_message ?? '';
                return (
                  <article
                    key={card.incident_id}
                    className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white p-3.5"
                  >
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px]">
                      <span className="font-mono font-semibold text-ink-900">
                        {card.incident_id}
                      </span>
                      <span className="inline-flex items-center gap-1 font-medium text-ink-900">
                        <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
                        {st.label}
                        {card.status === 'in_progress' && card.resolution_eta
                          ? ` · до ${card.resolution_eta}`
                          : ''}
                      </span>
                      <span className="font-mono text-ink-400">{card.appeals_count} обр.</span>
                      {card.updated_by && (
                        <span className="rounded bg-paper-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-700">
                          {card.updated_by}
                        </span>
                      )}
                    </div>

                    <h2 className="mt-1 break-words font-display text-sm font-bold text-ink-950">
                      {card.title}
                    </h2>
                    <div className="mt-0.5 truncate text-[11px] text-ink-500">
                      {card.department}
                      {card.room ? ` · ауд. ${card.room}` : ''}
                    </div>

                    <div className="mt-2.5 space-y-2">
                      <div className="flex items-center gap-1.5">
                        <Clock className="h-3.5 w-3.5 shrink-0 text-ink-400" />
                        <input
                          type="text"
                          value={etaVal}
                          onChange={(e) =>
                            setEtaDrafts((p) => ({ ...p, [card.incident_id]: e.target.value }))
                          }
                          placeholder="Ориентир (напр. 14:00)"
                          className="min-w-0 flex-1 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                        />
                      </div>

                      <div className="flex flex-wrap gap-1">
                        {[
                          { label: '+1 ч', val: computeClockEta(1) },
                          { label: '+2 ч', val: computeClockEta(2) },
                          { label: '14:00', val: '14:00' },
                          { label: '16:00', val: '16:00' },
                        ].map((preset) => (
                          <button
                            key={preset.label}
                            type="button"
                            onClick={() =>
                              setEtaDrafts((p) => ({ ...p, [card.incident_id]: preset.val }))
                            }
                            className="rounded border border-paper-200 bg-paper-50 px-2 py-0.5 font-mono text-[10px] text-ink-700"
                          >
                            {preset.label}
                          </button>
                        ))}
                      </div>

                      <input
                        type="text"
                        value={msgVal}
                        onChange={(e) =>
                          setMsgDrafts((p) => ({ ...p, [card.incident_id]: e.target.value }))
                        }
                        placeholder="Ответ студентам (опционально)"
                        className="w-full min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                      />

                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            updateStatus(card, 'in_progress', etaVal.trim() || computeClockEta(1))
                          }
                          className="inline-flex min-h-[36px] items-center justify-center gap-1 rounded-lg bg-ink-900 px-2.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Wrench className="h-3.5 w-3.5 text-teal-300" />
                          )}
                          Решается
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => updateStatus(card, 'resolved')}
                          className="inline-flex min-h-[36px] items-center justify-center gap-1 rounded-lg bg-signal-500 px-2.5 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Решена
                        </button>
                      </div>

                      {departments.length > 0 && (
                        <select
                          value={card.department}
                          disabled={isBusy}
                          onChange={(e) => updateDepartment(card, e.target.value)}
                          className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs text-ink-800"
                        >
                          {departments.map((d) => (
                            <option key={d.department_id} value={d.name}>
                              Служба: {d.name}
                            </option>
                          ))}
                        </select>
                      )}

                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        <a
                          href={`/api/incidents/${encodeURIComponent(card.incident_id)}/memo/pdf`}
                          className="inline-flex items-center gap-1 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1 text-[11px] font-medium text-ink-800"
                        >
                          <FileText className="h-3 w-3 text-signal-600" />
                          Записка PDF
                        </a>
                        {(reportersMap[card.incident_id]?.length ?? 0) > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setOpenReporters((prev) => ({
                                ...prev,
                                [card.incident_id]: !prev[card.incident_id],
                              }))
                            }
                            className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                              openReporters[card.incident_id]
                                ? 'border-ink-900 bg-ink-900 text-white'
                                : 'border-paper-200 bg-paper-50 text-ink-800'
                            }`}
                          >
                            <UserCheck
                              className={`h-3 w-3 ${
                                openReporters[card.incident_id] ? 'text-teal-300' : 'text-signal-600'
                              }`}
                            />
                            Авторы ({reportersMap[card.incident_id].length})
                            {openReporters[card.incident_id] ? (
                              <ChevronUp className="h-3 w-3" />
                            ) : (
                              <ChevronDown className="h-3 w-3" />
                            )}
                          </button>
                        )}
                      </div>

                      {openReporters[card.incident_id] &&
                        (reportersMap[card.incident_id]?.length ?? 0) > 0 && (
                          <div className="divide-y divide-paper-100 rounded-lg border border-paper-200 bg-paper-50/70">
                            {reportersMap[card.incident_id].map((r, i) => {
                              const who = [
                                r.username ? `@${r.username}` : null,
                                r.name || null,
                                r.tg_id ? `ID ${r.tg_id}` : null,
                              ]
                                .filter(Boolean)
                                .join(' · ');
                              return (
                                <div key={`${r.appeal_id}-${i}`} className="px-2.5 py-2 text-[11px]">
                                  <div className="font-mono font-semibold text-ink-900">
                                    {who || r.appeal_id}
                                  </div>
                                  <p className="mt-0.5 break-words text-ink-700">
                                    {r.message
                                      ? `«${r.message}»`
                                      : 'Текст обращения не сохранён (до обновления журнала).'}
                                  </p>
                                </div>
                              );
                            })}
                          </div>
                        )}

                      {card.photo_urls && card.photo_urls.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {card.photo_urls.map((url) => (
                            <a
                              key={url}
                              href={url}
                              target="_blank"
                              rel="noreferrer"
                              className="block h-14 w-20 overflow-hidden rounded-md border border-paper-200"
                            >
                              <img src={url} alt="Фото" className="h-full w-full object-cover" loading="lazy" />
                            </a>
                          ))}
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          </>
        )}
      </main>

      <nav className="fixed bottom-0 left-0 right-0 z-40 border-t border-paper-200 bg-white/95 px-2 pb-[max(0.4rem,env(safe-area-inset-bottom))] pt-1 backdrop-blur">
        <div className="mx-auto grid max-w-2xl grid-cols-3 gap-1">
          <button
            type="button"
            onClick={() => setTab('tasks')}
            className={`flex min-h-[44px] items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              tab === 'tasks' ? 'bg-ink-950 text-white' : 'text-ink-500'
            }`}
          >
            <Wrench className="h-3.5 w-3.5" />
            Задачи ({activeCount})
          </button>
          <button
            type="button"
            onClick={() => setTab('resolved')}
            className={`flex min-h-[44px] items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              tab === 'resolved' ? 'bg-signal-600 text-white' : 'text-ink-500'
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            Решённые ({counts.resolved})
          </button>
          <button
            type="button"
            onClick={() => {
              setTab('chat');
              setSeenChatCount(chatCount);
            }}
            className={`flex min-h-[44px] items-center justify-center gap-1 rounded-lg text-xs font-semibold transition ${
              tab === 'chat' ? 'bg-ink-950 text-white' : 'text-ink-500'
            }`}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            Чаты
            {unreadChat > 0 && (
              <span className="rounded-full bg-signal-500 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
                {unreadChat}
              </span>
            )}
          </button>
        </div>
      </nav>
    </div>
  );
};

import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Download,
  FileText,
  Loader2,
  Lock,
  LogOut,
  MessageSquare,
  Search,
  UserCheck,
  Wrench,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  AdminAccount,
  AdminId,
  Department,
  IncidentCard,
  IncidentStatus,
  OfficialMemoResponse,
  ReporterEntry,
} from '../types';
import { AdminChatPanel } from './AdminChatPanel';

const AUTH_STORAGE_KEY = 'unipulse_admin_account_v2';

interface Props {
  incidents: IncidentCard[];
  departments: Department[];
  onUpdate: (
    incidentId: string,
    payload: {
      status?: IncidentStatus;
      department?: string;
      operator_note?: string;
      resolution_eta?: string;
      public_status_message?: string;
      updated_by?: string;
    },
  ) => Promise<void>;
  onJumpToIncident: (incidentId: string) => void;
  onBackToPulse: () => void;
}

type AdminSection = 'tasks' | 'resolved' | 'chat';
type AdminFilter = 'all' | 'mine' | 'in_progress' | 'open';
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

function loadStoredAccount(): AdminAccount | null {
  try {
    const raw = window.sessionStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AdminAccount>;
    if (parsed.admin_id === '111' || parsed.admin_id === '222') {
      return {
        admin_id: parsed.admin_id,
        name: parsed.admin_id,
        label: parsed.label || `Кабинет ${parsed.admin_id}`,
      };
    }
  } catch {
    // ignore
  }
  return null;
}

export const AdminCabinetTab: React.FC<Props> = ({
  incidents,
  departments,
  onUpdate,
  onJumpToIncident,
  onBackToPulse,
}) => {
  const [account, setAccount] = useState<AdminAccount | null>(loadStoredAccount);
  const [password, setPassword] = useState('');
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [section, setSection] = useState<AdminSection>('tasks');
  const [chatCount, setChatCount] = useState(0);
  const [seenChatCount, setSeenChatCount] = useState(0);

  const [filter, setFilter] = useState<AdminFilter>('all');
  const [sortBy, setSortBy] = useState<AdminSort>('newest');
  const [deptFilter, setDeptFilter] = useState('ALL');
  const [search, setSearch] = useState('');
  const [etaDrafts, setEtaDrafts] = useState<Record<string, string>>({});
  const [msgDrafts, setMsgDrafts] = useState<Record<string, string>>({});
  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reportersMap, setReportersMap] = useState<Record<string, ReporterEntry[]>>({});
  const [openReporters, setOpenReporters] = useState<Record<string, boolean>>({});
  const [memoLoadingId, setMemoLoadingId] = useState<string | null>(null);
  const [activeMemo, setActiveMemo] = useState<OfficialMemoResponse | null>(null);
  const [memoCopied, setMemoCopied] = useState(false);

  const adminId: AdminId | null = account?.admin_id ?? null;

  // Фоновый счётчик новых сообщений в чатах + список авторов (TG ID) для админов
  useEffect(() => {
    if (!adminId) return;
    let cancelled = false;
    const check = async () => {
      try {
        const [resp, repRes] = await Promise.all([
          api.getAdminChat(100),
          api.getAdminReporters(),
        ]);
        if (cancelled) return;
        setChatCount(resp.count);
        if (section === 'chat') {
          setSeenChatCount(resp.count);
        }
        setReportersMap(repRes.reporters || {});
      } catch {
        // ignore transient errors
      }
    };
    check();
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') check();
    }, 3500);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [adminId, section]);

  const handleOpenMemo = async (incidentId: string) => {
    setMemoLoadingId(incidentId);
    setMemoCopied(false);
    try {
      const memo = await api.generateOfficialMemo(incidentId);
      setActiveMemo(memo);
    } finally {
      setMemoLoadingId(null);
    }
  };

  const handleCopyMemo = async () => {
    if (!activeMemo) return;
    const full = `${activeMemo.addressee}\nОт: ${activeMemo.from_unit}\n\nСЛУЖЕБНАЯ ЗАПИСКА № ${activeMemo.memo_number} от ${activeMemo.date}\nТема: ${activeMemo.subject}\n\n${activeMemo.body}`;
    try {
      await navigator.clipboard.writeText(full);
      setMemoCopied(true);
      window.setTimeout(() => setMemoCopied(false), 2500);
    } catch {
      // ignore
    }
  };

  const unreadChat = section === 'chat' ? 0 : Math.max(0, chatCount - seenChatCount);

  const counts = useMemo(() => {
    let inProgress = 0;
    let resolved = 0;
    let open = 0;
    let mine = 0;
    for (const c of incidents) {
      if (adminId && c.updated_by === adminId) mine += 1;
      if (c.status === 'in_progress') inProgress += 1;
      else if (c.status === 'resolved') resolved += 1;
      else if (c.status !== 'rejected') open += 1;
    }
    return { inProgress, resolved, open, mine };
  }, [incidents, adminId]);

  const activeCount = useMemo(
    () => incidents.filter((c) => c.status !== 'resolved').length,
    [incidents],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return incidents
      .filter((c) => {
        if (section === 'resolved') {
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
        if (deptFilter !== 'ALL' && c.department !== deptFilter) return false;
        if (!q) return true;
        const hay =
          `${c.incident_id} ${c.title} ${c.department} ${c.building || ''} ${c.room || ''}`.toLowerCase();
        return hay.includes(q);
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
        const ra = rank(a.status);
        const rb = rank(b.status);
        if (ra !== rb) return rb - ra;
        return b.priority_score - a.priority_score || b.appeals_count - a.appeals_count;
      });
  }, [incidents, section, filter, sortBy, deptFilter, search, adminId]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password.trim() || authBusy) return;
    setAuthBusy(true);
    setAuthError(null);
    try {
      const res = await api.adminLogin(password);
      const nextAcc: AdminAccount = {
        admin_id: res.admin_id,
        name: res.name,
        label: res.label,
      };
      try {
        window.sessionStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(nextAcc));
      } catch {
        // ignore storage errors
      }
      setAccount(nextAcc);
      setPassword('');
      setSection('tasks');
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Неверный пароль администратора.');
    } finally {
      setAuthBusy(false);
    }
  };

  const handleLogout = () => {
    try {
      window.sessionStorage.removeItem(AUTH_STORAGE_KEY);
    } catch {
      // ignore
    }
    setAccount(null);
    setPassword('');
    setAuthError(null);
    setSection('tasks');
  };

  const applyStatus = async (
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
      await onUpdate(card.incident_id, {
        status: nextStatus,
        resolution_eta: nextStatus === 'in_progress' ? eta : card.resolution_eta || '',
        public_status_message: customMsg,
        updated_by: adminId || undefined,
      });
    } finally {
      setBusyId(null);
    }
  };

  const applyPatch = async (
    card: IncidentCard,
    payload: {
      status?: IncidentStatus;
      department?: string;
      operator_note?: string;
    },
  ) => {
    setBusyId(card.incident_id);
    try {
      await onUpdate(card.incident_id, {
        ...payload,
        updated_by: adminId || undefined,
      });
    } finally {
      setBusyId(null);
    }
  };

  if (!account || !adminId) {
    return (
      <section className="mx-auto max-w-md py-6 sm:py-10">
        <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="border-b border-paper-200 px-5 py-4">
            <div className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-ink-950 text-teal-300">
                <Lock className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <h1 className="font-display text-base font-bold text-ink-950">
                  Вход в Админ-панель
                </h1>
                <p className="text-xs text-ink-500">
                  Личный кабинет службы ЧГУ (111 / 222) и внутренний чат
                </p>
              </div>
            </div>
          </div>

          <form onSubmit={handleLogin} className="space-y-4 p-5">
            <div>
              <label
                htmlFor="admin-password-input"
                className="block text-xs font-medium text-ink-700"
              >
                Пароль кабинета
              </label>
              <input
                id="admin-password-input"
                type="password"
                autoComplete="current-password"
                autoFocus
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (authError) setAuthError(null);
                }}
                placeholder="Введите пароль кабинета"
                className="mt-1.5 w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2.5 text-sm text-ink-950 focus:border-ink-900 focus:bg-white focus:outline-none"
              />
            </div>

            {authError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
                {authError}
              </div>
            )}

            <div className="flex items-center justify-between gap-2 pt-1">
              <button
                type="button"
                onClick={onBackToPulse}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-2 text-xs font-medium text-ink-700 transition hover:border-ink-900"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                К пульсу
              </button>

              <button
                type="submit"
                disabled={authBusy || !password.trim()}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg bg-ink-950 px-4 py-2 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-50"
              >
                {authBusy ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-300" />
                ) : (
                  <Lock className="h-3.5 w-3.5 text-teal-300" />
                )}
                Войти
              </button>
            </div>
          </form>
        </div>
      </section>
    );
  }

  return (
    <section className="space-y-4">
      {/* Верхняя сводка активного пользователя (111 или 222) */}
      <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-paper-200 px-4 py-4 sm:px-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-md bg-ink-950 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    adminId === '111' ? 'bg-teal-300' : 'bg-amber-300'
                  }`}
                />
                {adminId}
              </span>
              <h1 className="font-display text-lg font-bold text-ink-950">
                Админ-панель служб и ИТ
              </h1>
            </div>
            <p className="mt-0.5 text-xs text-ink-500">
              Синхронизировано с сайтом, Админ Mini App и Telegram-ботом @UniPulseAdm_Bot
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-paper-200 bg-paper-50 px-3 py-1.5 text-xs font-medium text-ink-800 transition hover:border-ink-900"
            >
              <LogOut className="h-3.5 w-3.5" />
              Выйти ({adminId})
            </button>
          </div>
        </div>

        {/* Переключатель: Задачи | Решённые | Чаты */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-200 bg-paper-50/70 px-4 py-2 sm:px-5">
          <div className="inline-flex flex-wrap rounded-lg border border-paper-200 bg-white p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setSection('tasks')}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                section === 'tasks'
                  ? 'bg-ink-950 text-white'
                  : 'text-ink-600 hover:text-ink-950'
              }`}
            >
              <Wrench className="h-3.5 w-3.5" />
              Задачи ({activeCount})
            </button>
            <button
              type="button"
              onClick={() => setSection('resolved')}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                section === 'resolved'
                  ? 'bg-signal-600 text-white'
                  : 'text-ink-600 hover:text-ink-950'
              }`}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Решённые ({counts.resolved})
            </button>
            <button
              type="button"
              onClick={() => {
                setSection('chat');
                setSeenChatCount(chatCount);
              }}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                section === 'chat'
                  ? 'bg-ink-950 text-white'
                  : 'text-ink-600 hover:text-ink-950'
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

          <span className="hidden font-mono text-[11px] text-ink-400 sm:inline">
            Мои действия: {counts.mine}
          </span>
        </div>

        <div className="grid grid-cols-3 divide-x divide-paper-200">
          <button
            type="button"
            onClick={() => {
              setSection('tasks');
              setFilter('open');
            }}
            className="p-3.5 text-left transition hover:bg-paper-50 sm:p-4"
          >
            <div className="font-display text-xl font-bold tabular-nums text-ink-950 sm:text-2xl">
              {counts.open}
            </div>
            <div className="mt-0.5 text-xs text-ink-500">Ожидают</div>
          </button>
          <button
            type="button"
            onClick={() => {
              setSection('tasks');
              setFilter('in_progress');
            }}
            className="bg-paper-50/70 p-3.5 text-left transition hover:bg-paper-100/70 sm:p-4"
          >
            <div className="font-display text-xl font-bold tabular-nums text-signal-warn sm:text-2xl">
              {counts.inProgress}
            </div>
            <div className="mt-0.5 text-xs text-ink-600">Решаются</div>
          </button>
          <button
            type="button"
            onClick={() => setSection('resolved')}
            className={`p-3.5 text-left transition hover:bg-signal-50/60 sm:p-4 ${
              section === 'resolved' ? 'bg-signal-50/70' : ''
            }`}
          >
            <div className="font-display text-xl font-bold tabular-nums text-signal-600 sm:text-2xl">
              {counts.resolved}
            </div>
            <div className="mt-0.5 text-xs text-ink-500">Решены →</div>
          </button>
        </div>
      </div>

      {/* Раздел 1: Внутренний чат кабинетов 111 <-> 222 */}
      {section === 'chat' ? (
        <AdminChatPanel
          adminId={adminId}
          source="web"
          incidents={incidents}
          onJumpToIncident={onJumpToIncident}
          onMessagesLoaded={(msgs) => {
            setChatCount(msgs.length);
            setSeenChatCount(msgs.length);
          }}
        />
      ) : (
        <>
          {/* Фильтры задач */}
          <div className="flex flex-col gap-2 rounded-xl border border-paper-200 bg-white p-3 lg:flex-row lg:items-center">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Поиск по INC-02, аудитории, корпусу или службе..."
                className="w-full rounded-lg border border-paper-200 bg-paper-50 py-2 pl-9 pr-3 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
              />
            </div>

            <div className="flex min-w-0 flex-wrap items-center gap-2">
              {section === 'resolved' ? (
                <div className="inline-flex items-center gap-1.5 rounded-lg border border-signal-200 bg-signal-50 px-3 py-1.5 text-xs font-medium text-signal-700">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  Архив решённых ({counts.resolved}) · скрыты с главного сайта
                </div>
              ) : (
                <div className="inline-flex flex-wrap rounded-lg border border-paper-200 bg-paper-50 p-0.5 text-xs">
                  {(
                    [
                      ['all', `Все активные (${activeCount})`],
                      ['mine', `Мои (${counts.mine})`],
                      ['in_progress', `Решаются (${counts.inProgress})`],
                      ['open', `Ожидают (${counts.open})`],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setFilter(id)}
                      className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                        filter === id ? 'bg-ink-950 text-white' : 'text-ink-600 hover:text-ink-950'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}

              <div className="inline-flex rounded-lg border border-paper-200 bg-paper-50 p-0.5 text-xs">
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
                    className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                      sortBy === id ? 'bg-ink-950 text-white' : 'text-ink-600 hover:text-ink-950'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <select
                value={deptFilter}
                onChange={(e) => setDeptFilter(e.target.value)}
                className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-white px-3 py-2 text-xs font-medium text-ink-900 sm:w-auto sm:max-w-[260px]"
              >
                <option value="ALL">Все службы ({departments.length})</option>
                {departments.map((d) => (
                  <option key={d.department_id} value={d.name}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Реестр задач */}
          <div className="space-y-3">
            {filtered.length === 0 ? (
              <div className="rounded-xl border border-paper-200 bg-white p-10 text-center text-sm text-ink-500">
                {section === 'resolved'
                  ? 'Решённых задач пока нет. Когда вы отметите проблему как «Решена», она исчезнет с сайта и перенесётся сюда.'
                  : 'По выбранным фильтрам активных задач нет.'}
              </div>
            ) : (
              filtered.map((card) => {
                const st = STATUS_META[card.status] || STATUS_META.new;
                const isBusy = busyId === card.incident_id;
                const etaVal = etaDrafts[card.incident_id] ?? card.resolution_eta ?? '';
                const msgVal = msgDrafts[card.incident_id] ?? card.public_status_message ?? '';
                const noteVal = noteDrafts[card.incident_id] ?? card.operator_note ?? '';
                const loc = [
                  card.building,
                  card.room ? (/^\d/.test(card.room) ? `ауд. ${card.room}` : card.room) : null,
                ]
                  .filter(Boolean)
                  .join(', ');

                const previewNotice =
                  msgVal.trim() ||
                  `Знаем про «${card.title}» — «${card.department}» уже на месте и устраняет проблему${
                    etaVal.trim() ? `, ориентир восстановления — ${etaVal.trim()}` : ''
                  }.`;

                return (
                  <article
                    key={card.incident_id}
                    className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-paper-200 px-4 py-3.5 sm:px-5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                          <span className="font-mono font-semibold text-ink-900">
                            {card.incident_id}
                          </span>
                          <span className="inline-flex items-center gap-1.5 font-medium text-ink-900">
                            <span className={`h-2 w-2 rounded-full ${st.dot}`} />
                            {st.label}
                            {card.status === 'in_progress' && card.resolution_eta
                              ? ` · до ${card.resolution_eta}`
                              : ''}
                          </span>
                          <span className="font-mono text-[11px] text-ink-400">
                            {card.appeals_count} обращ.
                          </span>
                          {card.updated_by && (
                            <span className="rounded bg-paper-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-700">
                              {card.updated_by}
                            </span>
                          )}
                        </div>
                        <h2 className="mt-1 break-words font-display text-sm font-bold text-ink-950 sm:text-base">
                          {card.title}
                        </h2>
                        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-ink-500">
                          <span className="font-medium text-ink-700">{card.department}</span>
                          {loc && <span>{loc}</span>}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => onJumpToIncident(card.incident_id)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs font-medium text-ink-800 transition hover:border-ink-900"
                      >
                        Досье
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    <div className="space-y-3 px-4 py-3.5 sm:px-5">
                      <div className="grid gap-2 sm:grid-cols-12">
                        <div className="min-w-0 sm:col-span-4">
                          <div className="flex items-center gap-1.5">
                            <Clock className="h-3.5 w-3.5 shrink-0 text-ink-400" />
                            <input
                              type="text"
                              value={etaVal}
                              onChange={(e) =>
                                setEtaDrafts((prev) => ({
                                  ...prev,
                                  [card.incident_id]: e.target.value,
                                }))
                              }
                              placeholder="Ориентир (напр. 14:00)"
                              className="w-full min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                            />
                          </div>
                          <div className="mt-1.5 flex flex-wrap gap-1">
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
                                  setEtaDrafts((prev) => ({
                                    ...prev,
                                    [card.incident_id]: preset.val,
                                  }))
                                }
                                className="rounded border border-paper-200 bg-paper-50 px-2 py-0.5 font-mono text-[10px] text-ink-700 hover:border-ink-900"
                              >
                                {preset.label}
                              </button>
                            ))}
                          </div>
                        </div>

                        <div className="min-w-0 sm:col-span-8">
                          <input
                            type="text"
                            value={msgVal}
                            onChange={(e) =>
                              setMsgDrafts((prev) => ({
                                ...prev,
                                [card.incident_id]: e.target.value,
                              }))
                            }
                            placeholder="Свой текст для студентов (если пусто — соберётся автоматически)"
                            className="w-full min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-3 py-1.5 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                          />
                          {card.status === 'in_progress' && (
                            <p className="mt-1.5 break-words text-[11px] leading-relaxed text-ink-500">
                              <span className="font-medium text-ink-700">Авто-ответ студентам:</span>{' '}
                              «{previewNotice}»
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            applyStatus(card, 'in_progress', etaVal.trim() || computeClockEta(1))
                          }
                          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-ink-900 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-50"
                        >
                          {isBusy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Wrench className="h-3.5 w-3.5 text-teal-300" />
                          )}
                          {card.status === 'in_progress'
                            ? 'Обновить ориентир'
                            : card.status === 'resolved'
                              ? 'Вернуть в работу'
                              : 'Проблема решается'}
                        </button>

                        {card.status !== 'resolved' && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => applyStatus(card, 'resolved')}
                            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-signal-500 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-signal-600 disabled:opacity-50"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Проблема решена
                          </button>
                        )}

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => applyPatch(card, { status: 'confirmed' })}
                          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900 disabled:opacity-50"
                        >
                          <Check className="h-3.5 w-3.5" />
                          Подтвердить
                        </button>

                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => applyPatch(card, { status: 'rejected' })}
                          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1.5 text-xs font-medium text-ink-700 transition hover:bg-paper-50 disabled:opacity-50"
                        >
                          <X className="h-3.5 w-3.5" />
                          Отклонить
                        </button>

                        <button
                          type="button"
                          disabled={memoLoadingId === card.incident_id}
                          onClick={() => handleOpenMemo(card.incident_id)}
                          className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-paper-50 px-3 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900 disabled:opacity-50"
                        >
                          {memoLoadingId === card.incident_id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin text-signal-600" />
                          ) : (
                            <FileText className="h-3.5 w-3.5 text-signal-600" />
                          )}
                          Служебная записка
                        </button>

                        {(reportersMap[card.incident_id]?.length ?? 0) > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setOpenReporters((prev) => ({
                                ...prev,
                                [card.incident_id]: !prev[card.incident_id],
                              }))
                            }
                            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                              openReporters[card.incident_id]
                                ? 'border-ink-900 bg-ink-900 text-white'
                                : 'border-paper-200 bg-paper-50 text-ink-900 hover:border-ink-900'
                            }`}
                          >
                            <UserCheck
                              className={`h-3.5 w-3.5 ${
                                openReporters[card.incident_id] ? 'text-teal-300' : 'text-signal-600'
                              }`}
                            />
                            Авторы ({reportersMap[card.incident_id].length})
                            {openReporters[card.incident_id] ? (
                              <ChevronUp className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" />
                            )}
                          </button>
                        )}
                      </div>

                      {/* Прикреплённые фото */}
                      {card.photo_urls && card.photo_urls.length > 0 && (
                        <div className="border-t border-paper-100 pt-2.5">
                          <div className="flex flex-wrap gap-2">
                            {card.photo_urls.map((url) => (
                              <a
                                key={url}
                                href={url}
                                target="_blank"
                                rel="noreferrer"
                                className="block h-16 w-24 overflow-hidden rounded-lg border border-paper-200 bg-paper-50 hover:border-ink-900"
                              >
                                <img
                                  src={url}
                                  alt="Фото поломки"
                                  className="h-full w-full object-cover"
                                  loading="lazy"
                                />
                              </a>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Раскрывающийся по кнопке «Авторы» список: кто написал и какое сообщение */}
                      {openReporters[card.incident_id] &&
                        (reportersMap[card.incident_id]?.length ?? 0) > 0 && (
                          <div className="space-y-2 rounded-lg border border-paper-200 bg-paper-50/70 p-3">
                            <div className="flex items-center justify-between text-[11px] font-semibold text-ink-700">
                              <span className="inline-flex items-center gap-1.5">
                                <UserCheck className="h-3.5 w-3.5 text-signal-600" />
                                Кто сообщил об этой проблеме ({reportersMap[card.incident_id].length})
                              </span>
                              <span className="font-mono text-[10px] font-normal text-ink-400">
                                видно только в Админ-панели
                              </span>
                            </div>
                            <div className="max-h-56 divide-y divide-paper-200/80 overflow-y-auto rounded-md border border-paper-200 bg-white">
                              {reportersMap[card.incident_id].map((r, i) => {
                                const who = [
                                  r.username ? `@${r.username}` : null,
                                  r.name || null,
                                  r.tg_id ? `ID ${r.tg_id}` : null,
                                ]
                                  .filter(Boolean)
                                  .join(' · ');
                                const chMap: Record<string, string> = {
                                  telegram: 'Telegram',
                                  telegram_voice: 'Голос',
                                  telegram_photo: 'Фото',
                                  miniapp: 'Mini App',
                                  web: 'Сайт',
                                };
                                let clock = '';
                                try {
                                  clock = new Date(r.created_at).toLocaleTimeString('ru-RU', {
                                    hour: '2-digit',
                                    minute: '2-digit',
                                  });
                                } catch {
                                  clock = '';
                                }
                                return (
                                  <div key={`${r.appeal_id}-${i}`} className="px-3 py-2 text-xs">
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="font-mono text-[11px] font-semibold text-ink-900">
                                        {who || r.appeal_id}
                                      </span>
                                      <span className="font-mono text-[10px] text-ink-400">
                                        {r.appeal_id}
                                        {r.channel ? ` · ${chMap[r.channel] || r.channel}` : ''}
                                        {clock ? ` · ${clock}` : ''}
                                      </span>
                                    </div>
                                    <p className="mt-1 break-words text-xs leading-relaxed text-ink-700">
                                      {r.message
                                        ? `«${r.message}»`
                                        : 'Текст обращения не сохранён (отправлено до обновления журнала).'}
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        )}

                      <div className="grid gap-2 border-t border-paper-100 pt-3 sm:grid-cols-2">
                        <select
                          value={card.department}
                          disabled={isBusy}
                          onChange={(e) => applyPatch(card, { department: e.target.value })}
                          className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs font-medium text-ink-900 focus:border-ink-900 focus:bg-white focus:outline-none"
                        >
                          {departments.map((d) => (
                            <option key={d.department_id} value={d.name}>
                              Служба: {d.name}
                            </option>
                          ))}
                        </select>

                        <div className="flex min-w-0 gap-1.5">
                          <input
                            type="text"
                            value={noteVal}
                            onChange={(e) =>
                              setNoteDrafts((prev) => ({
                                ...prev,
                                [card.incident_id]: e.target.value,
                              }))
                            }
                            placeholder="Комментарий сотрудника для PDF/CSV..."
                            className="min-w-0 flex-1 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
                          />
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => applyPatch(card, { operator_note: noteVal.trim() })}
                            className="shrink-0 rounded-lg border border-paper-200 bg-white px-3 text-xs font-medium text-ink-900 hover:border-ink-900"
                          >
                            Ок
                          </button>
                        </div>
                      </div>
                    </div>
                  </article>
                );
              })
            )}
          </div>
        </>
      )}

      {/* Модальное окно «Служебная записка проректору» */}
      {activeMemo && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink-950/60 p-3 backdrop-blur-sm sm:p-5"
          onClick={() => setActiveMemo(null)}
        >
          <div
            className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-paper-200 bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-2 border-b border-paper-200 px-5 py-3.5">
              <div className="min-w-0">
                <div className="font-mono text-[11px] text-signal-600">
                  СЛУЖЕБНАЯ ЗАПИСКА · № {activeMemo.memo_number} · {activeMemo.date}
                </div>
                <h2 className="truncate font-display text-base font-bold text-ink-950">
                  {activeMemo.subject}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setActiveMemo(null)}
                className="rounded-lg p-1.5 text-ink-500 hover:bg-paper-100 hover:text-ink-950"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4 p-5 text-xs leading-relaxed text-ink-900 sm:text-sm">
              <div className="ml-auto max-w-xs rounded-lg border border-paper-200 bg-paper-50 p-3 text-xs">
                <div className="font-semibold text-ink-950">{activeMemo.addressee}</div>
                <div className="text-ink-600">ФГБОУ ВО «ЧГУ им. А.А. Кадырова»</div>
                <div className="mt-1 text-ink-500">От: {activeMemo.from_unit}</div>
              </div>

              <div className="whitespace-pre-wrap rounded-lg border border-paper-200 bg-white p-4 text-xs leading-relaxed text-ink-900 sm:text-sm">
                {activeMemo.body}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-500">
                <span>
                  Служба: <strong className="text-ink-800">{activeMemo.department}</strong> · SLA{' '}
                  {activeMemo.sla_hours} ч · ID: {activeMemo.cited_ids.slice(0, 6).join(', ')}
                </span>
                <span className="font-mono text-[10px] text-ink-400">
                  {activeMemo.provider_used}
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-paper-200 bg-paper-50 px-5 py-3">
              <button
                type="button"
                onClick={handleCopyMemo}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3.5 py-1.5 text-xs font-medium text-ink-900 hover:border-ink-900"
              >
                <Copy className="h-3.5 w-3.5" />
                {memoCopied ? 'Скопировано!' : 'Копировать текст'}
              </button>
              <a
                href={`/api/incidents/${encodeURIComponent(activeMemo.incident_id)}/memo/pdf`}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-ink-950 px-4 py-1.5 text-xs font-semibold text-white hover:bg-ink-800"
              >
                <Download className="h-3.5 w-3.5 text-teal-300" />
                Скачать PDF
              </a>
            </div>
          </div>
        </div>
      )}
    </section>
  );
};

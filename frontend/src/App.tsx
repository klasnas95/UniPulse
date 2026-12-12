import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  Bot,
  Download,
  FileText,
  Gauge,
  Link2,
  Loader2,
  Lock,
  Plus,
  Search,
  Settings,
  Upload,
} from 'lucide-react';
import { api } from './api';
import { AdminCabinetTab } from './components/AdminCabinetTab';
import { AnalystChatTab } from './components/AnalystChatTab';
import { CampusHeatmap } from './components/CampusHeatmap';
import { EvalLabTab } from './components/EvalLabTab';
import { IncidentInspector } from './components/IncidentInspector';
import { NotificationsTab } from './components/NotificationsTab';
import { PulseMonitor } from './components/PulseMonitor';
import { ReportIncidentModal } from './components/ReportIncidentModal';
import { SettingsTab } from './components/SettingsTab';
import { UploadAndLiveTab } from './components/UploadAndLiveTab';
import type { AnalysisResult, IncidentCard } from './types';

type TabId = 'pulse' | 'admin' | 'analyst' | 'upload' | 'eval' | 'settings' | 'notifications';
type SortMode = 'newest' | 'count' | 'priority';

const SEV_DOT: Record<IncidentCard['severity'], string> = {
  critical: 'bg-signal-alert',
  high: 'bg-signal-warn',
  medium: 'bg-signal-500',
  low: 'bg-ink-400',
};

const STATUS_SHORT: Record<IncidentCard['status'], string> = {
  new: 'проверка',
  confirmed: 'подтверждено',
  routed: 'передано',
  in_progress: 'решается',
  resolved: 'решена',
  rejected: 'отклонено',
};

function getInitialTab(): TabId {
  if (window.location.pathname.startsWith('/admin')) return 'admin';
  const param = new URLSearchParams(window.location.search).get('tab');
  if (
    param === 'pulse' ||
    param === 'admin' ||
    param === 'analyst' ||
    param === 'upload' ||
    param === 'eval' ||
    param === 'settings' ||
    param === 'notifications'
  ) {
    return param;
  }
  return 'pulse';
}

export function App() {
  const [tab, setTab] = useState<TabId>(getInitialTab);
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [linkingCausal, setLinkingCausal] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [deptFilter, setDeptFilter] = useState('ALL');
  const [buildingFilter, setBuildingFilter] = useState('ALL');
  const [sevFilter, setSevFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState<SortMode>('newest');
  const [showAppealsRegistry, setShowAppealsRegistry] = useState(false);
  const [registryMode, setRegistryMode] = useState<'all' | 'singletons'>('all');
  const [registryLimit, setRegistryLimit] = useState(30);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const lastTotalRef = useRef<number | null>(null);
  const lastVersionRef = useRef<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 4500);
  };

  const refreshAnalysis = async (silent = false) => {
    try {
      const res = await api.getAnalysis();
      const prevTotal = lastTotalRef.current;
      const gotNewLive =
        silent && prevTotal !== null && res.summary.total_appeals > prevTotal;
      lastTotalRef.current = res.summary.total_appeals;

      setData(res);
      const activeList = res.incidents.filter((c) => c.status !== 'resolved');
      setSelectedId((prev) => {
        if (gotNewLive && activeList[0]?.is_live_updated) {
          return activeList[0].incident_id;
        }
        return prev && activeList.some((c) => c.incident_id === prev)
          ? prev
          : activeList[0]?.incident_id ?? null;
      });
      if (gotNewLive) {
        const top = res.incidents[0];
        showToast(
          top
            ? `Новое сообщение → [${top.incident_id}] ${top.title}`
            : 'Поступило новое сообщение о сбое',
        );
      }
      setError(null);
    } catch (err) {
      if (!silent) {
        setError(
          err instanceof Error
            ? err.message
            : 'Сервер UniPulse недоступен. Запустите 1_ЗАПУСТИТЬ_САЙТ.bat.',
        );
      }
    } finally {
      if (!silent) setLoading(false);
    }
  };

  const hasDataRef = useRef(false);
  useEffect(() => {
    hasDataRef.current = Boolean(data);
  }, [data]);

  useEffect(() => {
    refreshAnalysis(false);
    const onRecover = () => {
      if (!hasDataRef.current) {
        refreshAnalysis(false);
      }
    };
    window.addEventListener('online', onRecover);
    window.addEventListener('pageshow', onRecover);

    const id = window.setInterval(async () => {
      if (document.visibilityState !== 'visible') return;
      if (!hasDataRef.current) {
        await refreshAnalysis(false);
        return;
      }
      try {
        const pv = await api.getPulseVersion();
        if (lastVersionRef.current === null) {
          lastVersionRef.current = pv.version;
          return;
        }
        if (pv.version !== lastVersionRef.current) {
          lastVersionRef.current = pv.version;
          await refreshAnalysis(true);
        }
      } catch {
        // ignore transient network hiccup
      }
    }, 4000);
    return () => {
      window.clearInterval(id);
      window.removeEventListener('online', onRecover);
      window.removeEventListener('pageshow', onRecover);
    };
  }, []);

  const appealsById = useMemo(() => {
    const map = new Map<string, AnalysisResult['appeals'][number]>();
    if (data) {
      for (const a of data.appeals) map.set(a.id, a);
    }
    return map;
  }, [data]);

  const filteredIncidents = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    const list = data.incidents.filter((c) => {
      if (c.status === 'resolved') return false;
      if (deptFilter !== 'ALL' && c.department !== deptFilter) return false;
      if (sevFilter !== 'ALL' && c.severity !== sevFilter) return false;
      if (buildingFilter !== 'ALL') {
        const cardB = c.building || 'Весь вуз / не указан';
        if (cardB !== buildingFilter) return false;
      }
      if (!q) return true;
      const hay =
        `${c.incident_id} ${c.title} ${c.summary} ${c.department} ${c.building || ''} ${c.room || ''}`.toLowerCase();
      if (hay.includes(q)) return true;
      return c.appeal_ids.some((aid) => {
        if (aid.toLowerCase().includes(q)) return true;
        const ap = appealsById.get(aid);
        return ap ? ap.text_masked.toLowerCase().includes(q) : false;
      });
    });

    const sorted = [...list];
    if (sortBy === 'newest') {
      sorted.sort((a, b) => {
        const la = a.is_live_updated ? 1 : 0;
        const lb = b.is_live_updated ? 1 : 0;
        if (la !== lb) return lb - la;
        const ta = a.updated_at || a.date_last;
        const tb = b.updated_at || b.date_last;
        if (ta !== tb) return tb.localeCompare(ta);
        return b.priority_score - a.priority_score;
      });
    } else if (sortBy === 'count') {
      sorted.sort((a, b) => b.appeals_count - a.appeals_count || b.priority_score - a.priority_score);
    } else {
      sorted.sort((a, b) => b.priority_score - a.priority_score || b.appeals_count - a.appeals_count);
    }
    return sorted;
  }, [data, appealsById, search, deptFilter, buildingFilter, sevFilter, sortBy]);

  useEffect(() => {
    if (search.trim()) {
      setShowAppealsRegistry(true);
    }
  }, [search]);

  const filteredRegistryAppeals = useMemo(() => {
    if (!data) return [];
    const base = registryMode === 'singletons' ? data.singletons : data.appeals;
    const q = search.trim().toLowerCase();
    return base.filter((a) => {
      if (deptFilter !== 'ALL' && a.department !== deptFilter) return false;
      if (buildingFilter !== 'ALL') {
        const b = a.entities.building || 'Весь вуз / не указан';
        if (b !== buildingFilter) return false;
      }
      if (!q) return true;
      const hay =
        `${a.id} ${a.date} ${a.department} ${a.incident_id || ''} ${a.entities.building || ''} ${a.entities.room || ''} ${a.text_masked}`.toLowerCase();
      return hay.includes(q);
    });
  }, [data, registryMode, search, deptFilter, buildingFilter]);

  const activeIncident = useMemo(() => {
    if (!filteredIncidents.length) return null;
    return filteredIncidents.find((c) => c.incident_id === selectedId) || filteredIncidents[0];
  }, [filteredIncidents, selectedId]);

  const jumpToIncident = (incidentId: string) => {
    setDeptFilter('ALL');
    setBuildingFilter('ALL');
    setSevFilter('ALL');
    setSearch('');
    setSelectedId(incidentId);
    setTab('pulse');
    window.setTimeout(() => {
      const el = document.getElementById(`incident-${incidentId}`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 80);
  };

  const handleUpdateIncident = async (
    incidentId: string,
    payload: {
      status?: IncidentCard['status'];
      department?: string;
      operator_note?: string;
      resolution_eta?: string;
      public_status_message?: string;
      updated_by?: string;
    },
  ) => {
    const updated = await api.updateIncident(incidentId, payload);
    setData((prev) =>
      prev
        ? {
            ...prev,
            incidents: prev.incidents.map((c) => (c.incident_id === incidentId ? updated : c)),
          }
        : prev,
    );
    const label =
      payload.status === 'in_progress'
        ? `Статус ${incidentId}: Решается${payload.resolution_eta ? ` (до ${payload.resolution_eta})` : ''}`
        : payload.status === 'resolved'
          ? `Статус ${incidentId}: Решена`
          : `Карточка ${incidentId} обновлена`;
    showToast(label);
  };

  const handleDeepCausalLink = async () => {
    setLinkingCausal(true);
    try {
      const resp = await api.runDeepCausalLink();
      setData(resp.result);
      if (resp.links_applied > 0) {
        showToast(
          `ИИ (${resp.provider_used}) нашёл причинно-следственных связей: ${resp.links_applied}`,
        );
      } else {
        showToast(`ИИ (${resp.provider_used}) проверил обращения — новых скрытых связей не найдено`);
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Ошибка поиска связей ИИ');
    } finally {
      setLinkingCausal(false);
    }
  };

  const activeNotificationsCount = useMemo(() => {
    if (!data) return 0;
    return data.incidents.filter((c) => c.status === 'in_progress' || c.status === 'resolved').length;
  }, [data]);

  return (
    <div className="min-h-screen overflow-x-clip bg-paper-50 pb-24 text-ink-900 lg:pb-12">
      {/* Строгая минималистичная шапка */}
      <header className="sticky top-0 z-30 border-b border-paper-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-2 px-3 sm:gap-4 sm:px-6">
          <button
            type="button"
            onClick={() => setTab('pulse')}
            className="flex min-w-0 items-center gap-2 text-left sm:gap-2.5"
          >
            <svg viewBox="0 0 28 28" className="h-7 w-7 shrink-0" aria-hidden="true">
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
            <div className="truncate leading-none">
              <span className="font-display text-base font-bold text-ink-950">UniPulse</span>
              <span className="ml-2 hidden font-mono text-[11px] text-ink-400 xl:inline">
                ЧГУ им. А.А. Кадырова
              </span>
            </div>
          </button>

          {/* Основные пользовательские вкладки + Уведомления справа от Настроек */}
          <nav className="hidden h-full items-stretch gap-0.5 lg:flex">
            <TopTab active={tab === 'pulse'} onClick={() => setTab('pulse')} label="Пульс" />
            <TopTab active={tab === 'analyst'} onClick={() => setTab('analyst')} label="ИИ-Аналитик" />
            <TopTab active={tab === 'upload'} onClick={() => setTab('upload')} label="Загрузка CSV" />
            <TopTab active={tab === 'eval'} onClick={() => setTab('eval')} label="Качество ИИ" />
            <TopTab active={tab === 'settings'} onClick={() => setTab('settings')} label="Настройки" />
            <button
              type="button"
              onClick={() => setTab('notifications')}
              className={`relative flex items-center gap-1.5 px-2.5 text-xs font-medium transition ${
                tab === 'notifications' ? 'text-ink-950' : 'text-ink-400 hover:text-ink-900'
              }`}
            >
              <Bell className="h-3.5 w-3.5" />
              <span>Уведомления</span>
              {activeNotificationsCount > 0 && (
                <span className="rounded-full bg-signal-500 px-1.5 py-0.5 font-mono text-[10px] font-bold leading-none text-white">
                  {activeNotificationsCount}
                </span>
              )}
              {tab === 'notifications' && (
                <span className="absolute bottom-0 left-2.5 right-2.5 h-[2px] bg-ink-950" />
              )}
            </button>
          </nav>

          {/* Действия справа + отдельная кнопка Админ-панели */}
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => setReportOpen(true)}
              className="inline-flex min-h-[34px] items-center gap-1 whitespace-nowrap rounded-lg bg-signal-500 px-2.5 py-1.5 text-xs font-semibold text-white transition hover:bg-signal-600 sm:px-3"
            >
              <Plus className="h-3.5 w-3.5 shrink-0" />
              <span className="sm:hidden">Сбой</span>
              <span className="hidden sm:inline">Сообщить о сбое</span>
            </button>
            {data && tab === 'pulse' && (
              <button
                type="button"
                disabled={linkingCausal}
                onClick={handleDeepCausalLink}
                title="Найти причинно-следственные связи между обращениями через ИИ"
                className="hidden min-h-[34px] items-center gap-1.5 whitespace-nowrap rounded-lg border border-paper-200 bg-white px-2.5 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900 disabled:opacity-50 2xl:inline-flex"
              >
                {linkingCausal ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-signal-500" />
                ) : (
                  <Link2 className="h-3.5 w-3.5 text-signal-500" />
                )}
                Связи ИИ
              </button>
            )}
            <button
              type="button"
              onClick={() => setTab('notifications')}
              title="Уведомления и чат пользователей"
              className={`relative inline-flex min-h-[34px] items-center justify-center rounded-lg border px-2 py-1.5 text-xs font-medium transition lg:hidden ${
                tab === 'notifications'
                  ? 'border-ink-950 bg-ink-950 text-white'
                  : 'border-paper-200 bg-white text-ink-900 hover:border-ink-900'
              }`}
            >
              <Bell className="h-3.5 w-3.5" />
              {activeNotificationsCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-signal-500 px-1 font-mono text-[9px] font-bold text-white">
                  {activeNotificationsCount}
                </span>
              )}
            </button>
            <a
              href="/api/export/pdf"
              className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-paper-200 bg-white px-2 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900 sm:gap-1.5 sm:px-2.5"
            >
              <FileText className="h-3.5 w-3.5 text-ink-500" />
              <span className="hidden xs:inline sm:inline">PDF</span>
            </a>
            <a
              href="/api/export/csv"
              className="hidden min-h-[34px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-2.5 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900 sm:inline-flex"
            >
              <Download className="h-3.5 w-3.5 text-ink-500" />
              CSV
            </a>

            <div className="ml-0.5 border-l border-paper-200 pl-1.5 sm:ml-1 sm:pl-2">
              <button
                type="button"
                onClick={() => setTab('admin')}
                title="Вход в Админ-панель служб"
                className={`inline-flex min-h-[34px] items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-semibold transition sm:px-3 ${
                  tab === 'admin'
                    ? 'bg-ink-950 text-white'
                    : 'border border-paper-200 bg-paper-50 text-ink-900 hover:border-ink-900 hover:bg-white'
                }`}
              >
                <Lock className={`h-3.5 w-3.5 shrink-0 ${tab === 'admin' ? 'text-teal-300' : 'text-ink-500'}`} />
                <span className="sm:hidden">Админ</span>
                <span className="hidden sm:inline">Админ-панель</span>
              </button>
            </div>
          </div>
        </div>
      </header>

      {toast && (
        <div className="fixed left-1/2 top-16 z-50 w-[92%] max-w-md -translate-x-1/2 rounded-lg bg-ink-950 px-4 py-2.5 text-xs font-medium text-white shadow-lg">
          {toast}
        </div>
      )}

      <main className="mx-auto max-w-7xl space-y-5 px-3.5 pt-4 sm:px-6 sm:pt-6">
        {loading && (
          <div className="flex items-center justify-center gap-2 rounded-xl border border-paper-200 bg-white p-14 text-sm text-ink-500">
            <Loader2 className="h-4 w-4 animate-spin text-signal-500" />
            Анализируем обращения и строим пульс университета...
          </div>
        )}

        {error && !loading && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-950">
            <div className="font-semibold">Нет связи с сервером UniPulse</div>
            <p className="mt-1 text-xs">{error}</p>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                refreshAnalysis();
              }}
              className="mt-3 rounded-lg bg-ink-900 px-4 py-2 text-xs font-semibold text-white"
            >
              Повторить
            </button>
          </div>
        )}

        {!loading && data && tab === 'pulse' && (
          <>
            <PulseMonitor
              summary={data.summary}
              pulse={data.pulse}
              datasetName={data.dataset_name}
              onSelectIncident={jumpToIncident}
            />

            <CampusHeatmap
              buildings={data.building_stats}
              departments={data.department_stats}
              selectedBuilding={buildingFilter}
              selectedDepartment={deptFilter}
              onSelectBuilding={setBuildingFilter}
              onSelectDepartment={setDeptFilter}
            />

            {/* Поиск, фильтры и сортировка */}
            <section className="flex flex-col gap-2 rounded-xl border border-paper-200 bg-white p-3 lg:flex-row lg:items-center">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Поиск по ID (UP-0001), аудитории (3-21), сервису (UComplex) или тексту..."
                  className="w-full rounded-lg border border-paper-200 bg-paper-50 py-2 pl-9 pr-3 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
                />
              </div>

              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <div className="inline-flex rounded-lg border border-paper-200 bg-paper-50 p-0.5 text-xs">
                  {(
                    [
                      ['newest', 'Новые'],
                      ['count', 'По кол-ву'],
                      ['priority', 'По важности'],
                    ] as const
                  ).map(([mode, label]) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setSortBy(mode)}
                      className={`rounded-md px-2.5 py-1.5 font-medium transition ${
                        sortBy === mode
                          ? 'bg-ink-950 text-white'
                          : 'text-ink-600 hover:text-ink-950'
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
                  <option value="ALL">Все службы</option>
                  {data.departments.map((d) => (
                    <option key={d.department_id} value={d.name}>
                      {d.name}
                    </option>
                  ))}
                </select>

                <select
                  value={sevFilter}
                  onChange={(e) => setSevFilter(e.target.value)}
                  className="w-full min-w-0 max-w-full rounded-lg border border-paper-200 bg-white px-3 py-2 text-xs font-medium text-ink-900 sm:w-auto"
                >
                  <option value="ALL">Любой приоритет</option>
                  <option value="critical">Критические</option>
                  <option value="high">Высокие</option>
                  <option value="medium">Средние</option>
                  <option value="low">Низкие</option>
                </select>
              </div>
            </section>

            {/* Редакционный двухколоночный Командный центр */}
            {filteredIncidents.length === 0 ? (
              <div className="rounded-xl border border-paper-200 bg-white p-10 text-center text-sm text-ink-500">
                По выбранным фильтрам инцидентов нет.
              </div>
            ) : (
              <section className="grid items-start gap-4 lg:grid-cols-12">
                {/* Левый реестр с тонкими линиями */}
                <div className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white lg:col-span-4">
                  <div className="flex items-center justify-between border-b border-paper-200 px-4 py-2.5 text-xs">
                    <span className="font-semibold text-ink-900">
                      Проблемы ({filteredIncidents.length})
                    </span>
                    <span className="font-mono text-[11px] text-ink-400">
                      {data.summary.llm_mode_used.split(':')[0]}
                    </span>
                  </div>

                  <div className="divide-y divide-paper-100 lg:max-h-[820px] lg:overflow-y-auto">
                    {filteredIncidents.map((inc) => {
                      const isSelected = activeIncident?.incident_id === inc.incident_id;
                      const loc = [
                        inc.building,
                        inc.room ? (/^\d/.test(inc.room) ? `ауд. ${inc.room}` : inc.room) : null,
                      ]
                        .filter(Boolean)
                        .join(', ');
                      return (
                        <button
                          key={inc.incident_id}
                          type="button"
                          onClick={() => {
                            setSelectedId(inc.incident_id);
                            if (window.innerWidth < 1024) {
                              window.setTimeout(() => {
                                document
                                  .getElementById(`incident-${inc.incident_id}`)
                                  ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                              }, 50);
                            }
                          }}
                          className={`flex w-full items-start justify-between gap-3 px-4 py-3 text-left transition ${
                            isSelected ? 'bg-ink-900 text-white' : 'bg-white hover:bg-paper-50'
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2 font-mono text-[11px]">
                              <span className={`h-1.5 w-1.5 rounded-full ${SEV_DOT[inc.severity]}`} />
                              <span className={isSelected ? 'text-teal-300' : 'text-ink-500'}>
                                {inc.incident_id}
                              </span>
                              {inc.is_live_updated && (
                                <span
                                  className={`rounded px-1 py-0.5 text-[9px] font-bold ${
                                    isSelected
                                      ? 'bg-teal-400/20 text-teal-200'
                                      : 'bg-signal-500/15 text-signal-600'
                                  }`}
                                >
                                  LIVE
                                </span>
                              )}
                              <span
                                className={
                                  inc.status === 'in_progress'
                                    ? isSelected
                                      ? 'text-amber-300'
                                      : 'font-semibold text-signal-warn'
                                    : inc.status === 'resolved'
                                      ? isSelected
                                        ? 'text-teal-300'
                                        : 'font-semibold text-signal-600'
                                      : isSelected
                                        ? 'text-white/45'
                                        : 'text-ink-400'
                                }
                              >
                                · {STATUS_SHORT[inc.status]}
                                {inc.status === 'in_progress' && inc.resolution_eta
                                  ? ` (${inc.resolution_eta})`
                                  : ''}
                              </span>
                            </div>

                            <div className="mt-1 line-clamp-2 text-xs font-semibold leading-snug sm:text-[13px]">
                              {inc.title}
                            </div>

                            <div
                              className={`mt-1 truncate text-[11px] ${
                                isSelected ? 'text-white/60' : 'text-ink-400'
                              }`}
                            >
                              {inc.department}
                              {loc ? ` · ${loc}` : ''}
                            </div>
                          </div>

                          <span
                            className={`shrink-0 font-mono text-xs font-bold tabular-nums ${
                              isSelected ? 'text-teal-300' : 'text-ink-900'
                            }`}
                          >
                            {inc.appeals_count}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Правая рабочая область — Досье выбранной проблемы */}
                <div className="min-w-0 lg:sticky lg:top-20 lg:col-span-8">
                  {activeIncident && (
                    <IncidentInspector
                      card={activeIncident}
                      allAppealsById={appealsById}
                      departments={data.departments}
                      onCardEnriched={(updated) => {
                        setData((prev) =>
                          prev
                            ? {
                                ...prev,
                                incidents: prev.incidents.map((c) =>
                                  c.incident_id === updated.incident_id ? updated : c,
                                ),
                              }
                            : prev,
                        );
                      }}
                    />
                  )}
                </div>
              </section>
            )}

            {/* Реестр всех исходных обращений из CSV + Единичные сигналы */}
            <section className="overflow-hidden rounded-xl border border-paper-200 bg-white">
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
                <div className="min-w-0">
                  <h2 className="font-display text-sm font-semibold text-ink-900">
                    Реестр обращений ({filteredRegistryAppeals.length} из {data.appeals.length})
                  </h2>
                  <p className="truncate text-xs text-ink-400">
                    Файл {data.dataset_name} · сгруппировано {data.summary.grouped_appeals_count}, одиночных {data.singletons.length}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="inline-flex rounded-lg border border-paper-200 bg-paper-50 p-0.5 text-xs">
                    <button
                      type="button"
                      onClick={() => {
                        setRegistryMode('all');
                        setRegistryLimit(30);
                        setShowAppealsRegistry(true);
                      }}
                      className={`rounded-md px-2.5 py-1 font-medium transition ${
                        registryMode === 'all' ? 'bg-ink-950 text-white' : 'text-ink-600 hover:text-ink-950'
                      }`}
                    >
                      Все ({data.appeals.length})
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRegistryMode('singletons');
                        setRegistryLimit(30);
                        setShowAppealsRegistry(true);
                      }}
                      className={`rounded-md px-2.5 py-1 font-medium transition ${
                        registryMode === 'singletons' ? 'bg-ink-950 text-white' : 'text-ink-600 hover:text-ink-950'
                      }`}
                    >
                      Одиночные ({data.singletons.length})
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowAppealsRegistry((v) => !v)}
                    className="rounded-lg border border-paper-200 px-3 py-1.5 text-xs font-medium text-ink-900 hover:border-ink-900"
                  >
                    {showAppealsRegistry ? 'Свернуть' : 'Показать'}
                  </button>
                </div>
              </div>

              {showAppealsRegistry && (
                <div className="border-t border-paper-200">
                  {filteredRegistryAppeals.length === 0 ? (
                    <div className="px-5 py-6 text-center text-xs text-ink-500">
                      По текущим фильтрам обращений нет.
                    </div>
                  ) : (
                    <>
                      <div className="max-h-96 divide-y divide-paper-100 overflow-y-auto px-5">
                        {filteredRegistryAppeals.slice(0, registryLimit).map((a) => (
                          <div key={a.id} className="py-2.5 text-xs">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[11px] text-ink-400">
                                <span className="font-semibold text-ink-900">{a.id}</span>
                                <span>{a.date}</span>
                                <span className="font-sans text-signal-600">{a.department}</span>
                                {a.entities.building && <span className="font-sans">{a.entities.building}</span>}
                                {a.entities.room && <span>ауд. {a.entities.room}</span>}
                              </div>
                              {a.incident_id ? (
                                <button
                                  type="button"
                                  onClick={() => jumpToIncident(a.incident_id!)}
                                  className="shrink-0 rounded border border-paper-200 bg-paper-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-ink-900 transition hover:border-ink-900"
                                >
                                  {a.incident_id} →
                                </button>
                              ) : (
                                <span className="shrink-0 font-mono text-[10px] text-ink-400">
                                  одиночное
                                </span>
                              )}
                            </div>
                            <p className="mt-1 break-words text-ink-800">{a.text_masked}</p>
                          </div>
                        ))}
                      </div>
                      {filteredRegistryAppeals.length > registryLimit && (
                        <div className="border-t border-paper-200 px-5 py-2.5 text-center">
                          <button
                            type="button"
                            onClick={() => setRegistryLimit((n) => n + 50)}
                            className="rounded-lg border border-paper-200 bg-paper-50 px-3.5 py-1.5 text-xs font-medium text-ink-900 transition hover:border-ink-900"
                          >
                            Показать ещё 50 (показано {registryLimit} из {filteredRegistryAppeals.length})
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}
            </section>
          </>
        )}

        {!loading && data && tab === 'admin' && (
          <AdminCabinetTab
            incidents={data.incidents}
            departments={data.departments}
            onUpdate={handleUpdateIncident}
            onJumpToIncident={jumpToIncident}
            onBackToPulse={() => setTab('pulse')}
          />
        )}

        {!loading && data && (
          <div className={tab === 'analyst' ? 'block' : 'hidden'}>
            <AnalystChatTab datasetName={data.dataset_name} onJumpToIncident={jumpToIncident} />
          </div>
        )}

        {!loading && tab === 'upload' && (
          <UploadAndLiveTab
            onAnalysisReady={(res, msg) => {
              setData(res);
              setSelectedId(res.incidents[0]?.incident_id ?? null);
              setBuildingFilter('ALL');
              setDeptFilter('ALL');
              setTab('pulse');
              showToast(msg);
            }}
            onLiveAdded={async () => {
              await refreshAnalysis();
              showToast('Обращение принято и добавлено на дашборд');
            }}
          />
        )}

        {!loading && tab === 'eval' && <EvalLabTab />}

        {!loading && tab === 'settings' && <SettingsTab onSaved={(msg) => showToast(msg)} />}

        {!loading && data && tab === 'notifications' && (
          <NotificationsTab
            incidents={data.incidents}
            onJumpToIncident={jumpToIncident}
            onIncidentVerified={(updated, ok) => {
              setData((prev) =>
                prev
                  ? {
                      ...prev,
                      incidents: prev.incidents.map((c) =>
                        c.incident_id === updated.incident_id ? updated : c,
                      ),
                    }
                  : prev,
              );
              showToast(
                ok
                  ? `Спасибо! Подтверждено решение ${updated.incident_id}`
                  : `Проблема ${updated.incident_id} возвращена в очередь службы («На проверке»)`,
              );
            }}
          />
        )}

        {/* Отдельный служебный подвал с отдельным входом в Админ-панель */}
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-paper-200 pt-4 text-xs text-ink-400">
          <span>UniPulse · ЧГУ им. А.А. Кадырова</span>
          <div className="flex items-center gap-2">
            <a
              href="/api/export/csv"
              className="inline-flex min-h-[32px] items-center gap-1 rounded-lg border border-paper-200 bg-white px-2.5 py-1 text-xs font-medium text-ink-700 transition hover:border-ink-900 sm:hidden"
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </a>
            {tab !== 'admin' && (
              <button
                type="button"
                onClick={() => {
                  setTab('admin');
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}
                className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1 text-xs font-medium text-ink-800 transition hover:border-ink-900"
              >
                <Lock className="h-3.5 w-3.5 text-ink-500" />
                Вход в админ-панель
              </button>
            )}
          </div>
        </footer>
      </main>

      <ReportIncidentModal
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        onSubmitted={async (incidentId) => {
          await refreshAnalysis();
          showToast(
            incidentId
              ? `Сообщение принято и связано с ${incidentId}`
              : 'Сообщение о сбое добавлено на дашборд',
          );
        }}
        onJumpToIncident={jumpToIncident}
      />

      {/* Минималистичная мобильная панель внизу экрана (5 основных разделов) */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 border-t border-paper-200 bg-white/95 px-1 pb-[max(0.4rem,env(safe-area-inset-bottom))] pt-1 backdrop-blur lg:hidden">
        <div className="grid grid-cols-5">
          <MobileTab active={tab === 'pulse'} onClick={() => setTab('pulse')} icon={<Activity className="h-4 w-4" />} label="Пульс" />
          <MobileTab active={tab === 'analyst'} onClick={() => setTab('analyst')} icon={<Bot className="h-4 w-4" />} label="Аналитик" />
          <MobileTab active={tab === 'upload'} onClick={() => setTab('upload')} icon={<Upload className="h-4 w-4" />} label="CSV" />
          <MobileTab active={tab === 'eval'} onClick={() => setTab('eval')} icon={<Gauge className="h-4 w-4" />} label="Качество" />
          <MobileTab active={tab === 'settings'} onClick={() => setTab('settings')} icon={<Settings className="h-4 w-4" />} label="ИИ" />
        </div>
      </nav>
    </div>
  );
}

const TopTab: React.FC<{ active: boolean; onClick: () => void; label: string }> = ({
  active,
  onClick,
  label,
}) => (
  <button
    type="button"
    onClick={onClick}
    className={`relative flex items-center px-3 text-xs font-medium transition ${
      active ? 'text-ink-950' : 'text-ink-400 hover:text-ink-900'
    }`}
  >
    {label}
    {active && <span className="absolute bottom-0 left-3 right-3 h-[2px] bg-ink-950" />}
  </button>
);

const MobileTab: React.FC<{
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}> = ({ active, onClick, icon, label }) => (
  <button
    type="button"
    onClick={onClick}
    className={`flex min-h-[46px] flex-col items-center justify-center gap-0.5 text-[10px] font-medium transition ${
      active ? 'text-ink-950' : 'text-ink-400'
    }`}
  >
    <span className={active ? 'text-signal-600' : ''}>{icon}</span>
    <span>{label}</span>
  </button>
);

export default App;

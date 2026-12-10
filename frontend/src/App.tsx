import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Bot,
  ChevronRight,
  Download,
  FileText,
  Gauge,
  Loader2,
  MapPin,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';
import { api } from './api';
import { AnalystChatTab } from './components/AnalystChatTab';
import { CampusHeatmap } from './components/CampusHeatmap';
import { EvalLabTab } from './components/EvalLabTab';
import { IncidentInspector } from './components/IncidentInspector';
import { PulseMonitor } from './components/PulseMonitor';
import { SettingsTab } from './components/SettingsTab';
import { UploadAndLiveTab } from './components/UploadAndLiveTab';
import type { AnalysisResult, IncidentCard } from './types';

type TabId = 'pulse' | 'analyst' | 'upload' | 'eval' | 'settings';

const SEV_DOT: Record<IncidentCard['severity'], string> = {
  critical: 'bg-rose-500',
  high: 'bg-amber-500',
  medium: 'bg-mint-500',
  low: 'bg-slate-400',
};

const STATUS_SHORT: Record<IncidentCard['status'], string> = {
  new: 'На проверке',
  confirmed: 'Подтверждено',
  routed: 'Передано',
  rejected: 'Отклонено',
};

export function App() {
  const [tab, setTab] = useState<TabId>('pulse');
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [enrichingAll, setEnrichingAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [deptFilter, setDeptFilter] = useState('ALL');
  const [buildingFilter, setBuildingFilter] = useState('ALL');
  const [sevFilter, setSevFilter] = useState('ALL');
  const [showSingletons, setShowSingletons] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 4500);
  };

  const refreshAnalysis = async () => {
    try {
      const res = await api.getAnalysis();
      setData(res);
      setSelectedId((prev) =>
        prev && res.incidents.some((c) => c.incident_id === prev)
          ? prev
          : res.incidents[0]?.incident_id ?? null,
      );
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Сервер UniPulse недоступен. Запустите 1_ЗАПУСТИТЬ_САЙТ.bat.',
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refreshAnalysis();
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
    return data.incidents.filter((c) => {
      if (deptFilter !== 'ALL' && c.department !== deptFilter) return false;
      if (sevFilter !== 'ALL' && c.severity !== sevFilter) return false;
      if (buildingFilter !== 'ALL') {
        const cardB = c.building || 'Весь вуз / не указан';
        if (cardB !== buildingFilter) return false;
      }
      if (!q) return true;
      const hay =
        `${c.incident_id} ${c.title} ${c.summary} ${c.department} ${c.building || ''} ${c.room || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }, [data, search, deptFilter, buildingFilter, sevFilter]);

  const activeIncident = useMemo(() => {
    if (!filteredIncidents.length) return null;
    return (
      filteredIncidents.find((c) => c.incident_id === selectedId) || filteredIncidents[0]
    );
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
    payload: { status?: IncidentCard['status']; department?: string; operator_note?: string },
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
    showToast(`Карточка ${incidentId} обновлена`);
  };

  const handleEnrichOne = async (incidentId: string) => {
    const updated = await api.enrichIncident(incidentId);
    setData((prev) =>
      prev
        ? {
            ...prev,
            summary: { ...prev.summary, llm_mode_used: updated.generation_mode },
            incidents: prev.incidents.map((c) => (c.incident_id === incidentId ? updated : c)),
          }
        : prev,
    );
    showToast(`ИИ (${updated.generation_mode}) обновил разбор карточки ${incidentId}`);
  };

  const handleEnrichAll = async () => {
    setEnrichingAll(true);
    try {
      const updated = await api.enrichTopIncidents(8);
      setData(updated);
      showToast(`Топ-8 приоритетных карточек разобраны через ${updated.summary.llm_mode_used}`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : 'Ошибка ИИ-обогащения');
    } finally {
      setEnrichingAll(false);
    }
  };

  const handleDetach = async (incidentId: string, appealId: string) => {
    const updated = await api.detachAppeal(incidentId, appealId);
    setData(updated);
    showToast(`Обращение ${appealId} откреплено в единичные сигналы`);
  };

  const handleMerge = async (sourceId: string, targetId: string) => {
    const updated = await api.mergeIncidents(sourceId, targetId);
    setData(updated);
    setSelectedId(targetId);
    showToast(`Карточка ${sourceId} объединена с ${targetId}`);
  };

  return (
    <div className="min-h-screen bg-mint-50 pb-24 sm:pb-12">
      {/* Верхняя шапка */}
      <header className="sticky top-0 z-30 border-b border-mint-200/80 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-2 px-3.5 py-2.5 sm:px-5">
          <button
            type="button"
            onClick={() => setTab('pulse')}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-petrol-900 text-mint-200">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="font-display text-base font-extrabold leading-none text-petrol-950">
                UniPulse
              </div>
              <div className="mt-0.5 text-[11px] text-slate-500">
                ЧГУ им. А.А. Кадырова · Цифровой пульс
              </div>
            </div>
          </button>

          {/* Десктоп-навигация */}
          <nav className="hidden items-center gap-1 rounded-xl bg-mint-50 p-1 lg:flex">
            <NavBtn active={tab === 'pulse'} onClick={() => setTab('pulse')} icon={<Activity className="h-4 w-4" />} label="Пульс и проблемы" />
            <NavBtn active={tab === 'analyst'} onClick={() => setTab('analyst')} icon={<Bot className="h-4 w-4" />} label="ИИ-Аналитик" />
            <NavBtn active={tab === 'upload'} onClick={() => setTab('upload')} icon={<Upload className="h-4 w-4" />} label="Загрузка и тест" />
            <NavBtn active={tab === 'eval'} onClick={() => setTab('eval')} icon={<Gauge className="h-4 w-4" />} label="Качество ИИ" />
            <NavBtn active={tab === 'settings'} onClick={() => setTab('settings')} icon={<Settings className="h-4 w-4" />} label="Настройки ИИ" />
          </nav>

          {/* Быстрые действия: ИИ-разбор + экспорт */}
          <div className="flex items-center gap-1.5">
            {data && tab === 'pulse' && (
              <button
                type="button"
                disabled={enrichingAll}
                onClick={handleEnrichAll}
                className="hidden min-h-[36px] items-center gap-1.5 rounded-xl bg-mint-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-mint-500 disabled:opacity-50 sm:inline-flex"
              >
                {enrichingAll ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                <span>ИИ-разбор топ-8</span>
              </button>
            )}
            <a
              href="/api/export/pdf"
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl bg-petrol-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-petrol-800"
            >
              <FileText className="h-3.5 w-3.5" />
              <span>PDF</span>
            </a>
            <a
              href="/api/export/csv"
              className="inline-flex min-h-[36px] items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-petrol-900 transition hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">CSV</span>
            </a>
          </div>
        </div>
      </header>

      {/* Уведомление */}
      {toast && (
        <div className="fixed left-1/2 top-16 z-50 w-[92%] max-w-md -translate-x-1/2 rounded-xl bg-petrol-900 px-4 py-3 text-xs font-medium text-white shadow-xl ring-1 ring-mint-500/40">
          {toast}
        </div>
      )}

      <main className="mx-auto max-w-7xl space-y-5 px-3.5 pt-4 sm:px-5 sm:pt-5">
        {loading && (
          <div className="flex items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white p-12 text-sm text-slate-600">
            <Loader2 className="h-5 w-5 animate-spin text-mint-600" />
            Анализируем обращения и строим пульс университета...
          </div>
        )}

        {error && !loading && (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-900">
            <div className="font-bold">Ошибка подключения к серверу UniPulse</div>
            <p className="mt-1 text-xs">{error}</p>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                refreshAnalysis();
              }}
              className="mt-3 rounded-xl bg-petrol-900 px-4 py-2 text-xs font-semibold text-white"
            >
              Повторить подключение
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

            {/* Карта очагов корпусов и загрузка служб */}
            <CampusHeatmap
              buildings={data.building_stats}
              departments={data.department_stats}
              selectedBuilding={buildingFilter}
              selectedDepartment={deptFilter}
              onSelectBuilding={setBuildingFilter}
              onSelectDepartment={setDeptFilter}
            />

            {/* Полоса поиска, фильтров и Щита ПДн */}
            <section className="space-y-2.5 rounded-2xl border border-slate-200/90 bg-white p-3.5">
              <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Поиск по аудитории (305), сервису (UComplex) или проблеме..."
                    className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm focus:border-mint-500 focus:bg-white focus:outline-none"
                  />
                </div>

                <div className="grid grid-cols-2 gap-2 sm:flex">
                  <select
                    value={deptFilter}
                    onChange={(e) => setDeptFilter(e.target.value)}
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-petrol-900"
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
                    className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-petrol-900"
                  >
                    <option value="ALL">Любая важность</option>
                    <option value="critical">Критические</option>
                    <option value="high">Высокие</option>
                    <option value="medium">Средние</option>
                    <option value="low">Низкие</option>
                  </select>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-600">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-petrol-900">
                    <ShieldCheck className="h-4 w-4 text-mint-600" />
                    Щит ПДн: скрыто {data.summary.pii_total_redacted}
                  </span>
                  <span>
                    Восстановлено локаций из текста:{' '}
                    <strong className="text-petrol-900">{data.summary.recovered_locations_count}</strong>
                  </span>
                  <span>
                    Режим карточек:{' '}
                    <strong className="font-mono text-petrol-900">{data.summary.llm_mode_used}</strong>
                  </span>
                </div>

                <button
                  type="button"
                  disabled={enrichingAll}
                  onClick={handleEnrichAll}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-mint-100 px-2.5 py-1 font-semibold text-petrol-950 sm:hidden"
                >
                  {enrichingAll ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5 text-mint-600" />}
                  ИИ-разбор топ-8
                </button>
              </div>
            </section>

            {/* Двухколоночный Командный центр (слева лента, справа Инспектор проблемы) */}
            {filteredIncidents.length === 0 ? (
              <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                По выбранным фильтрам карточек не найдено. Сбросьте фильтры корпуса/службы.
              </div>
            ) : (
              <section className="grid items-start gap-4 lg:grid-cols-12">
                {/* Левая колонка: компактный список приоритетных проблем */}
                <div className="space-y-2 lg:col-span-5 lg:max-h-[820px] lg:overflow-y-auto lg:pr-1">
                  <div className="px-1 text-xs font-semibold text-slate-500">
                    Выявленные проблемы ({filteredIncidents.length}) — нажмите, чтобы открыть разбор:
                  </div>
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
                        className={`flex w-full items-start justify-between gap-2.5 rounded-2xl border p-3.5 text-left transition ${
                          isSelected
                            ? 'border-petrol-900 bg-petrol-900 text-white shadow-sm'
                            : 'border-slate-200/90 bg-white text-petrol-950 hover:border-mint-500/50 hover:bg-mint-50/40'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                            <span className={`h-2 w-2 rounded-full ${SEV_DOT[inc.severity]}`} />
                            <span
                              className={`font-mono font-bold ${
                                isSelected ? 'text-mint-200' : 'text-petrol-800'
                              }`}
                            >
                              {inc.incident_id}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                                isSelected
                                  ? 'bg-white/15 text-mint-100'
                                  : 'bg-slate-100 text-slate-600'
                              }`}
                            >
                              {STATUS_SHORT[inc.status]}
                            </span>
                            {!inc.generation_mode.startsWith('extractive') && (
                              <span
                                className={`inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[10px] font-semibold ${
                                  isSelected
                                    ? 'bg-mint-500/30 text-mint-100'
                                    : 'bg-mint-100 text-petrol-900'
                                }`}
                              >
                                <Sparkles className="h-2.5 w-2.5" />
                                ИИ
                              </span>
                            )}
                          </div>

                          <div className="mt-1.5 line-clamp-2 font-display text-sm font-bold leading-snug">
                            {inc.title}
                          </div>

                          <div
                            className={`mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] ${
                              isSelected ? 'text-mint-200/85' : 'text-slate-500'
                            }`}
                          >
                            <span className="truncate">{inc.department}</span>
                            {loc && (
                              <span className="inline-flex items-center gap-0.5">
                                <MapPin className="h-3 w-3" />
                                {loc}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="flex shrink-0 flex-col items-end justify-between gap-2">
                          <span
                            className={`rounded-lg px-2 py-0.5 font-mono text-xs font-bold tabular-nums ${
                              isSelected
                                ? 'bg-mint-500/30 text-white'
                                : 'bg-mint-100 text-petrol-900'
                            }`}
                          >
                            {inc.appeals_count}
                          </span>
                          <ChevronRight
                            className={`h-4 w-4 ${isSelected ? 'text-mint-200' : 'text-slate-400'}`}
                          />
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* Правая колонка: подробный Инспектор выбранной проблемы */}
                <div className="lg:sticky lg:top-20 lg:col-span-7">
                  {activeIncident && (
                    <IncidentInspector
                      card={activeIncident}
                      allAppealsById={appealsById}
                      departments={data.departments}
                      otherIncidents={data.incidents.filter(
                        (x) => x.incident_id !== activeIncident.incident_id,
                      )}
                      onUpdate={handleUpdateIncident}
                      onEnrich={handleEnrichOne}
                      onDetach={handleDetach}
                      onMerge={handleMerge}
                    />
                  )}
                </div>
              </section>
            )}

            {/* Единичные сигналы */}
            <section className="rounded-2xl border border-slate-200/90 bg-white p-4">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-display text-sm font-bold text-petrol-950">
                    Единичные сигналы ({data.singletons.length})
                  </h2>
                  <p className="text-xs text-slate-500">
                    Не объединяются искусственно, так как для них нет подтверждённого системного совпадения
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowSingletons((v) => !v)}
                  className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-petrol-900 hover:bg-slate-50"
                >
                  {showSingletons ? 'Свернуть' : 'Показать список'}
                </button>
              </div>

              {showSingletons && (
                <div className="mt-3 max-h-80 space-y-1.5 overflow-y-auto">
                  {data.singletons.map((s) => (
                    <div
                      key={s.id}
                      className="rounded-xl bg-slate-50 p-2.5 text-xs ring-1 ring-slate-200/70"
                    >
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                        <span className="font-mono font-semibold text-petrol-800">{s.id}</span>
                        <span>{s.date}</span>
                        <span className="font-medium text-mint-600">{s.department}</span>
                        {s.entities.building && <span>{s.entities.building}</span>}
                        {s.entities.room && <span>ауд. {s.entities.room}</span>}
                      </div>
                      <p className="mt-1 text-slate-800">{s.text_masked}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {!loading && data && tab === 'analyst' && (
          <AnalystChatTab
            datasetName={data.dataset_name}
            onJumpToIncident={jumpToIncident}
          />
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
              showToast('Новое обращение обработано и добавлено на дашборд');
            }}
          />
        )}

        {!loading && tab === 'eval' && <EvalLabTab />}

        {!loading && tab === 'settings' && (
          <SettingsTab onSaved={(msg) => showToast(msg)} />
        )}
      </main>

      {/* Нижняя мобильная навигация (5 чётких кнопок под палец!) */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 border-t border-mint-200 bg-white/95 px-1.5 pb-[max(0.45rem,env(safe-area-inset-bottom))] pt-1.5 backdrop-blur lg:hidden">
        <div className="grid grid-cols-5 gap-1">
          <MobileNavBtn active={tab === 'pulse'} onClick={() => setTab('pulse')} icon={<Activity className="h-5 w-5" />} label="Пульс" />
          <MobileNavBtn active={tab === 'analyst'} onClick={() => setTab('analyst')} icon={<Bot className="h-5 w-5" />} label="Аналитик" />
          <MobileNavBtn active={tab === 'upload'} onClick={() => setTab('upload')} icon={<Upload className="h-5 w-5" />} label="CSV" />
          <MobileNavBtn active={tab === 'eval'} onClick={() => setTab('eval')} icon={<Gauge className="h-5 w-5" />} label="Качество" />
          <MobileNavBtn active={tab === 'settings'} onClick={() => setTab('settings')} icon={<Settings className="h-5 w-5" />} label="ИИ" />
        </div>
      </nav>
    </div>
  );
}

const NavBtn: React.FC<{
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}> = ({ active, onClick, icon, label }) => (
  <button
    type="button"
    onClick={onClick}
    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
      active ? 'bg-petrol-900 text-white' : 'text-petrol-800 hover:bg-mint-100'
    }`}
  >
    {icon}
    {label}
  </button>
);

const MobileNavBtn: React.FC<{
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}> = ({ active, onClick, icon, label }) => (
  <button
    type="button"
    onClick={onClick}
    className={`flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-xl text-[10px] font-semibold transition ${
      active ? 'bg-petrol-900 text-white' : 'text-slate-600'
    }`}
  >
    {icon}
    <span>{label}</span>
  </button>
);

export default App;

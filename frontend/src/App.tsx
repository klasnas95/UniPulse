import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Download,
  FileText,
  Gauge,
  Loader2,
  Search,
  Settings,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { api } from './api';
import { EvalLabTab } from './components/EvalLabTab';
import { IncidentCardItem } from './components/IncidentCardItem';
import { PulseMonitor } from './components/PulseMonitor';
import { SettingsTab } from './components/SettingsTab';
import { UploadAndLiveTab } from './components/UploadAndLiveTab';
import type { AnalysisResult, IncidentCard } from './types';

type TabId = 'pulse' | 'upload' | 'eval' | 'settings';

export function App() {
  const [tab, setTab] = useState<TabId>('pulse');
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [deptFilter, setDeptFilter] = useState('ALL');
  const [sevFilter, setSevFilter] = useState('ALL');
  const [showSingletons, setShowSingletons] = useState(false);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 4500);
  };

  const refreshAnalysis = async () => {
    try {
      const res = await api.getAnalysis();
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось загрузить анализ');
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
      if (!q) return true;
      const hay = `${c.incident_id} ${c.title} ${c.summary} ${c.department} ${c.building || ''} ${c.room || ''}`.toLowerCase();
      return hay.includes(q);
    });
  }, [data, search, deptFilter, sevFilter]);

  const handleSelectIncidentFromPulse = (incidentId: string) => {
    setDeptFilter('ALL');
    setSevFilter('ALL');
    setSearch('');
    setHighlightedId(incidentId);
    window.setTimeout(() => {
      const el = document.getElementById(`incident-${incidentId}`);
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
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

  const handleDetach = async (incidentId: string, appealId: string) => {
    const updated = await api.detachAppeal(incidentId, appealId);
    setData(updated);
    showToast(`Обращение ${appealId} откреплено в единичные сигналы`);
  };

  const handleMerge = async (sourceId: string, targetId: string) => {
    const updated = await api.mergeIncidents(sourceId, targetId);
    setData(updated);
    showToast(`Карточка ${sourceId} объединена с ${targetId}`);
  };

  return (
    <div className="min-h-screen bg-mint-50 pb-24 sm:pb-10">
      {/* Верхняя шапка (десктоп + компактная мобильная) */}
      <header className="sticky top-0 z-30 border-b border-mint-200/80 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-2.5">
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
          </div>

          {/* Навигация для планшетов и ПК */}
          <nav className="hidden items-center gap-1 rounded-xl bg-mint-50 p-1 sm:flex">
            <NavBtn active={tab === 'pulse'} onClick={() => setTab('pulse')} icon={<Activity className="h-4 w-4" />} label="Пульс и проблемы" />
            <NavBtn active={tab === 'upload'} onClick={() => setTab('upload')} icon={<Upload className="h-4 w-4" />} label="Загрузка и тест" />
            <NavBtn active={tab === 'eval'} onClick={() => setTab('eval')} icon={<Gauge className="h-4 w-4" />} label="Качество ИИ" />
            <NavBtn active={tab === 'settings'} onClick={() => setTab('settings')} icon={<Settings className="h-4 w-4" />} label="Настройки ИИ" />
          </nav>

          {/* Кнопки экспорта */}
          <div className="flex items-center gap-1.5">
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
            <a
              href="/api/export/json"
              className="hidden min-h-[36px] items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-petrol-900 transition hover:bg-slate-50 md:inline-flex"
            >
              JSON
            </a>
          </div>
        </div>
      </header>

      {/* Всплывающее уведомление */}
      {toast && (
        <div className="fixed left-1/2 top-16 z-50 w-[92%] max-w-md -translate-x-1/2 rounded-xl bg-petrol-900 px-4 py-3 text-xs font-medium text-white shadow-xl ring-1 ring-mint-500/40">
          {toast}
        </div>
      )}

      <main className="mx-auto max-w-6xl space-y-5 px-3.5 pt-4 sm:px-4 sm:pt-6">
        {loading && (
          <div className="flex items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white p-12 text-sm text-slate-600">
            <Loader2 className="h-5 w-5 animate-spin text-mint-600" />
            Анализируем обращения и строим пульс университета...
          </div>
        )}

        {error && !loading && (
          <div className="rounded-2xl bg-rose-50 p-4 text-sm text-rose-800 ring-1 ring-rose-200">
            {error}
          </div>
        )}

        {!loading && data && tab === 'pulse' && (
          <>
            <PulseMonitor
              summary={data.summary}
              pulse={data.pulse}
              datasetName={data.dataset_name}
              onSelectIncident={handleSelectIncidentFromPulse}
            />

            {/* Полоса фильтров и Щита ПДн */}
            <section className="flex flex-col gap-2.5 rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm sm:flex-row sm:items-center">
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
                  <option value="ALL">Все подразделения</option>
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
            </section>

            {/* Информационная полоса Щита ПДн и восстановленных локаций */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-mint-100/80 px-3.5 py-2.5 text-xs text-petrol-900 ring-1 ring-mint-200">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span className="inline-flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-4 w-4 text-mint-600" />
                  Персональные данные замаскированы до анализа ({data.summary.pii_total_redacted})
                </span>
                <span>
                  Восстановлено пропущенных локаций из текста: <strong>{data.summary.recovered_locations_count}</strong>
                </span>
              </div>
              <span className="text-slate-600">
                Показано карточек: <strong>{filteredIncidents.length}</strong> из {data.incidents.length}
              </span>
            </div>

            {/* Список карточек проблем */}
            <section className="space-y-3.5">
              {filteredIncidents.length === 0 ? (
                <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
                  По выбранным фильтрам карточек не найдено. Сбросьте фильтр или загрузите новый CSV.
                </div>
              ) : (
                filteredIncidents.map((card) => (
                  <IncidentCardItem
                    key={card.incident_id}
                    card={card}
                    allAppealsById={appealsById}
                    departments={data.departments}
                    otherIncidents={data.incidents.filter((x) => x.incident_id !== card.incident_id)}
                    highlighted={highlightedId === card.incident_id}
                    onUpdate={handleUpdateIncident}
                    onDetach={handleDetach}
                    onMerge={handleMerge}
                  />
                ))
              )}
            </section>

            {/* Единичные обращения (не объединены без основания!) */}
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-display text-sm font-bold text-petrol-950">
                    Единичные сигналы ({data.singletons.length})
                  </h2>
                  <p className="text-xs text-slate-500">
                    ИИ не объединяет эти обращения искусственно, так как для них нет системного совпадения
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

        {!loading && tab === 'upload' && (
          <UploadAndLiveTab
            onAnalysisReady={(res, msg) => {
              setData(res);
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
          <SettingsTab
            onSaved={(msg) => {
              showToast(msg);
            }}
          />
        )}
      </main>

      {/* Нижняя мобильная панель навигации (идеально для показа с телефона на защите!) */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 border-t border-mint-200 bg-white/95 px-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-1.5 backdrop-blur sm:hidden">
        <div className="grid grid-cols-4 gap-1">
          <MobileNavBtn active={tab === 'pulse'} onClick={() => setTab('pulse')} icon={<Activity className="h-5 w-5" />} label="Пульс" />
          <MobileNavBtn active={tab === 'upload'} onClick={() => setTab('upload')} icon={<Upload className="h-5 w-5" />} label="Загрузка" />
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
      active ? 'bg-petrol-900 text-white shadow-sm' : 'text-petrol-800 hover:bg-mint-100'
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
    className={`flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-xl text-[11px] font-semibold transition ${
      active ? 'bg-petrol-900 text-white' : 'text-slate-600'
    }`}
  >
    {icon}
    <span>{label}</span>
  </button>
);

export default App;

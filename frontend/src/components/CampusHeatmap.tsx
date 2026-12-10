import React from 'react';
import { Building2, Flame, Layers, RotateCcw } from 'lucide-react';
import type { BuildingStat, DepartmentStat } from '../types';

interface Props {
  buildings: BuildingStat[];
  departments: DepartmentStat[];
  selectedBuilding: string;
  selectedDepartment: string;
  onSelectBuilding: (building: string) => void;
  onSelectDepartment: (department: string) => void;
}

export const CampusHeatmap: React.FC<Props> = ({
  buildings,
  departments,
  selectedBuilding,
  selectedDepartment,
  onSelectBuilding,
  onSelectDepartment,
}) => {
  const maxDeptAppeals = Math.max(1, ...departments.map((d) => d.appeals_count));

  return (
    <section className="grid gap-4 lg:grid-cols-12">
      {/* Левая часть: Тепловая карта корпусов и общежитий ЧГУ */}
      <div className="rounded-2xl border border-slate-200/90 bg-white p-4 lg:col-span-7">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-mint-600" />
            <h2 className="font-display text-sm font-bold text-petrol-950">
              Очаги проблем по корпусам ЧГУ
            </h2>
          </div>
          {selectedBuilding !== 'ALL' && (
            <button
              type="button"
              onClick={() => onSelectBuilding('ALL')}
              className="inline-flex items-center gap-1 rounded-lg bg-mint-50 px-2 py-1 text-xs font-medium text-petrol-900 hover:bg-mint-100"
            >
              <RotateCcw className="h-3 w-3" />
              Все корпуса
            </button>
          )}
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {buildings.map((b) => {
            const active = selectedBuilding === b.building;
            const hot = b.critical_count >= 2;
            const warm = b.critical_count === 1;

            const surfaceCls = active
              ? 'bg-petrol-900 text-white border-petrol-900'
              : hot
                ? 'bg-rose-50/90 text-petrol-950 border-rose-200 hover:border-rose-300'
                : warm
                  ? 'bg-amber-50/85 text-petrol-950 border-amber-200 hover:border-amber-300'
                  : 'bg-mint-50/80 text-petrol-950 border-mint-200/80 hover:border-mint-500/50';

            return (
              <button
                key={b.building}
                type="button"
                onClick={() => onSelectBuilding(active ? 'ALL' : b.building)}
                className={`flex flex-col justify-between rounded-xl border p-3 text-left transition ${surfaceCls}`}
              >
                <div className="flex items-start justify-between gap-1.5">
                  <span className="text-xs font-bold leading-tight">{b.building}</span>
                  {b.critical_count > 0 && (
                    <span
                      className={`inline-flex shrink-0 items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                        active
                          ? 'bg-rose-500/30 text-rose-100'
                          : 'bg-rose-100 text-rose-800'
                      }`}
                    >
                      <Flame className="h-2.5 w-2.5" />
                      {b.critical_count}
                    </span>
                  )}
                </div>

                <div className="mt-2.5 flex items-baseline justify-between gap-2">
                  <span className="font-mono text-lg font-bold tabular-nums leading-none">
                    {b.appeals_count}
                  </span>
                  <span className={`text-[11px] ${active ? 'text-mint-200' : 'text-slate-600'}`}>
                    {b.incidents_count} проблем
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Правая часть: Нагрузка на подразделения ЧГУ */}
      <div className="rounded-2xl border border-slate-200/90 bg-white p-4 lg:col-span-5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-mint-600" />
            <h2 className="font-display text-sm font-bold text-petrol-950">
              Нагрузка на службы
            </h2>
          </div>
          {selectedDepartment !== 'ALL' && (
            <button
              type="button"
              onClick={() => onSelectDepartment('ALL')}
              className="inline-flex items-center gap-1 rounded-lg bg-mint-50 px-2 py-1 text-xs font-medium text-petrol-900 hover:bg-mint-100"
            >
              <RotateCcw className="h-3 w-3" />
              Сбросить
            </button>
          )}
        </div>

        <div className="mt-3 space-y-2">
          {departments.slice(0, 7).map((d) => {
            const active = selectedDepartment === d.department;
            const pct = Math.max(8, Math.round((d.appeals_count / maxDeptAppeals) * 100));
            return (
              <button
                key={d.department}
                type="button"
                onClick={() => onSelectDepartment(active ? 'ALL' : d.department)}
                className={`block w-full rounded-xl px-2.5 py-2 text-left transition ${
                  active ? 'bg-petrol-900 text-white' : 'hover:bg-mint-50'
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate font-semibold">{d.department}</span>
                  <span
                    className={`shrink-0 font-mono text-[11px] tabular-nums ${
                      active ? 'text-mint-200' : 'text-slate-600'
                    }`}
                  >
                    {d.appeals_count} · {d.incidents_count} гр.
                  </span>
                </div>
                <div
                  className={`mt-1.5 h-1.5 w-full overflow-hidden rounded-full ${
                    active ? 'bg-white/15' : 'bg-mint-100'
                  }`}
                >
                  <div
                    className={`h-full rounded-full transition-all ${
                      active ? 'bg-mint-200' : 'bg-mint-600'
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
};

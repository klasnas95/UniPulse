import React, { useState } from 'react';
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
  const [showAllDepts, setShowAllDepts] = useState(false);
  const maxBuilding = Math.max(1, ...buildings.map((b) => b.appeals_count));
  const maxDept = Math.max(1, ...departments.map((d) => d.appeals_count));
  const visibleDepts = showAllDepts ? departments : departments.slice(0, 7);

  return (
    <section className="grid gap-4 lg:grid-cols-12">
      {/* Строгая матрица корпусов ЧГУ */}
      <div className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white lg:col-span-7">
        <div className="flex items-center justify-between gap-2 border-b border-paper-200 px-4 py-3">
          <h2 className="min-w-0 truncate font-display text-sm font-semibold text-ink-900">
            Очаги по корпусам ЧГУ
          </h2>
          {selectedBuilding !== 'ALL' ? (
            <button
              type="button"
              onClick={() => onSelectBuilding('ALL')}
              className="shrink-0 text-xs font-medium text-signal-600 hover:underline"
            >
              Сбросить фильтр
            </button>
          ) : (
            <span className="shrink-0 font-mono text-[11px] text-ink-400">нажмите для фильтра</span>
          )}
        </div>

        <div className="grid grid-cols-2 divide-x divide-y divide-paper-200 sm:grid-cols-4">
          {buildings.map((b) => {
            const active = selectedBuilding === b.building;
            const barPct = Math.max(8, Math.round((b.appeals_count / maxBuilding) * 100));
            return (
              <button
                key={b.building}
                type="button"
                onClick={() => onSelectBuilding(active ? 'ALL' : b.building)}
                className={`flex min-w-0 flex-col justify-between p-3 text-left transition sm:p-3.5 ${
                  active ? 'bg-ink-900 text-white' : 'bg-white hover:bg-paper-50'
                }`}
              >
                <div className="flex min-w-0 items-start justify-between gap-1.5">
                  <span className="min-w-0 break-words text-xs font-semibold leading-snug">{b.building}</span>
                  {b.critical_count > 0 && (
                    <span
                      className={`mt-0.5 h-2 w-2 shrink-0 rounded-full ${
                        active ? 'bg-rose-400' : 'bg-signal-alert'
                      }`}
                      title={`Высокий/критический приоритет: ${b.critical_count}`}
                    />
                  )}
                </div>

                <div className="mt-3">
                  <div className="flex items-baseline justify-between">
                    <span className="font-mono text-lg font-bold tabular-nums leading-none">
                      {b.appeals_count}
                    </span>
                    <span className={`text-[11px] ${active ? 'text-white/65' : 'text-ink-400'}`}>
                      {b.incidents_count} гр.
                    </span>
                  </div>
                  <div
                    className={`mt-2 h-[2px] w-full ${active ? 'bg-white/15' : 'bg-paper-200'}`}
                  >
                    <div
                      className={`h-full ${
                        b.critical_count >= 2
                          ? active
                            ? 'bg-rose-400'
                            : 'bg-signal-alert'
                          : active
                            ? 'bg-teal-300'
                            : 'bg-signal-500'
                      }`}
                      style={{ width: `${barPct}%` }}
                    />
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Строгая сводка нагрузки на подразделения */}
      <div className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white lg:col-span-5">
        <div className="flex items-center justify-between gap-2 border-b border-paper-200 px-4 py-3">
          <h2 className="min-w-0 truncate font-display text-sm font-semibold text-ink-900">
            Нагрузка на подразделения ({departments.length})
          </h2>
          {selectedDepartment !== 'ALL' ? (
            <button
              type="button"
              onClick={() => onSelectDepartment('ALL')}
              className="shrink-0 text-xs font-medium text-signal-600 hover:underline"
            >
              Все службы
            </button>
          ) : (
            <span className="shrink-0 font-mono text-[11px] text-ink-400">обращ. / групп</span>
          )}
        </div>

        <div className="divide-y divide-paper-100">
          {visibleDepts.map((d) => {
            const active = selectedDepartment === d.department;
            const pct = Math.max(6, Math.round((d.appeals_count / maxDept) * 100));
            return (
              <button
                key={d.department}
                type="button"
                onClick={() => onSelectDepartment(active ? 'ALL' : d.department)}
                className={`block w-full px-4 py-2.5 text-left transition ${
                  active ? 'bg-ink-900 text-white' : 'hover:bg-paper-50'
                }`}
              >
                <div className="flex min-w-0 items-center justify-between gap-2 text-xs">
                  <span className="min-w-0 truncate font-medium">{d.department}</span>
                  <span
                    className={`shrink-0 font-mono text-[11px] tabular-nums ${
                      active ? 'text-teal-200' : 'text-ink-500'
                    }`}
                  >
                    {d.appeals_count} / {d.incidents_count}
                  </span>
                </div>
                <div
                  className={`mt-1.5 h-[2px] w-full ${active ? 'bg-white/15' : 'bg-paper-100'}`}
                >
                  <div
                    className={`h-full ${active ? 'bg-teal-300' : 'bg-ink-900'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </button>
            );
          })}
        </div>

        {departments.length > 7 && (
          <button
            type="button"
            onClick={() => setShowAllDepts((v) => !v)}
            className="w-full border-t border-paper-200 px-4 py-2 text-center text-xs font-medium text-ink-600 transition hover:bg-paper-50 hover:text-ink-950"
          >
            {showAllDepts
              ? 'Свернуть до топ-7'
              : `Показать все ${departments.length} подразделений ЧГУ`}
          </button>
        )}
      </div>
    </section>
  );
};

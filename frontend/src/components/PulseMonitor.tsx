import React from 'react';
import { Activity, AlertTriangle, Clock, ShieldCheck } from 'lucide-react';
import type { AnalysisSummary, PulsePoint } from '../types';

interface Props {
  summary: AnalysisSummary;
  pulse: PulsePoint[];
  datasetName: string;
  onSelectIncident: (incidentId: string) => void;
}

export const PulseMonitor: React.FC<Props> = ({
  summary,
  pulse,
  datasetName,
  onSelectIncident,
}) => {
  const width = 760;
  const height = 165;
  const padX = 28;
  const padY = 22;

  const maxCount = Math.max(1, ...pulse.map((p) => p.total_appeals));
  const points = pulse.map((p, i) => {
    const x =
      pulse.length > 1
        ? padX + (i / (pulse.length - 1)) * (width - padX * 2)
        : width / 2;
    const norm = p.total_appeals / maxCount;
    const y = height - padY - norm * (height - padY * 2 - 14);
    return { ...p, x, y };
  });

  // Строим ломаную с характерными «пульсовыми» углами
  const linePath = points
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
    .join(' ');

  const areaPath =
    points.length > 0
      ? `${linePath} L ${points[points.length - 1].x.toFixed(1)} ${(height - padY).toFixed(1)} L ${points[0].x.toFixed(1)} ${(height - padY).toFixed(1)} Z`
      : '';

  const anomalies = points.filter((p) => p.is_anomaly);
  const manualHours = (summary.manual_estimate_minutes / 60).toFixed(1);

  return (
    <section className="relative overflow-hidden rounded-2xl bg-petrol-900 text-white shadow-lg ring-1 ring-white/10">
      {/* Тонкие концентрические кольца в духе титульного слайда UniPulse */}
      <svg
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 opacity-15"
        viewBox="0 0 300 300"
      >
        {[55, 85, 115, 145].map((r) => (
          <circle
            key={r}
            cx="150"
            cy="150"
            r={r}
            fill="none"
            stroke="#8EE0D2"
            strokeWidth="1"
          />
        ))}
      </svg>

      <div className="relative p-4 sm:p-6">
        {/* Верхняя строка */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-500/20 text-mint-200 ring-1 ring-mint-500/40">
              <Activity className="h-5 w-5" />
            </span>
            <div>
              <h1 className="font-display text-lg font-bold tracking-tight sm:text-xl">
                Пульс университета
              </h1>
              <p className="text-xs text-mint-200/80">
                Набор: <span className="font-mono text-mint-100">{datasetName}</span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-mint-100">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-300" />
              Щит ПДн: скрыто <strong className="tabular-nums">{summary.pii_total_redacted}</strong>
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-mint-100">
              <Clock className="h-3.5 w-3.5 text-mint-200" />
              <strong className="tabular-nums">{summary.processing_seconds} с</strong> вместо ~{manualHours} ч
            </span>
          </div>
        </div>

        {/* 3 главных KPI как на слайде 7 кейса */}
        <div className="grid grid-cols-3 gap-2.5 sm:gap-4">
          <div className="rounded-xl bg-white/[0.06] p-3 ring-1 ring-white/10 sm:p-4">
            <div className="font-mono text-2xl font-bold tabular-nums text-white sm:text-3xl">
              {summary.total_appeals}
            </div>
            <div className="mt-0.5 text-xs text-mint-200/80 sm:text-sm">Обращений</div>
          </div>

          <div className="rounded-xl bg-white/[0.06] p-3 ring-1 ring-white/10 sm:p-4">
            <div className="font-mono text-2xl font-bold tabular-nums text-emerald-300 sm:text-3xl">
              {summary.total_incidents}
            </div>
            <div className="mt-0.5 text-xs text-mint-200/80 sm:text-sm">
              Групп проблем
              {summary.systemic_incidents > 0 && (
                <span className="ml-1 hidden text-emerald-200 sm:inline">
                  ({summary.systemic_incidents} системн.)
                </span>
              )}
            </div>
          </div>

          <div className="rounded-xl bg-mint-500/20 p-3 ring-1 ring-mint-500/40 sm:p-4">
            <div className="font-mono text-2xl font-bold tabular-nums text-white sm:text-3xl">
              {summary.largest_incident_size}
            </div>
            <div className="mt-0.5 text-xs text-mint-100 sm:text-sm">Макс. инцидент</div>
          </div>
        </div>

        {/* Интерактивный ЭКГ-график потока обращений */}
        {points.length > 0 && (
          <div className="mt-4 rounded-xl bg-petrol-950/75 p-3 ring-1 ring-white/10">
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-mint-200/80">
              <span>Динамика сигналов по дням (нажмите на красный пик, чтобы открыть проблему)</span>
              {anomalies.length > 0 ? (
                <span className="inline-flex items-center gap-1 font-medium text-rose-300">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  Обнаружено всплесков: {anomalies.length}
                </span>
              ) : (
                <span className="text-emerald-300">Аномальных всплесков не выявлено</span>
              )}
            </div>

            <div className="w-full">
              <svg
                viewBox={`0 0 ${width} ${height}`}
                className="h-32 w-full sm:h-40"
                role="img"
                aria-label="График пульса обращений по дням"
              >
                <defs>
                  <linearGradient id="pulseFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#14B8A6" stopOpacity="0.34" />
                    <stop offset="100%" stopColor="#14B8A6" stopOpacity="0.0" />
                  </linearGradient>
                </defs>

                {/* Горизонтальные направляющие */}
                {[0.25, 0.5, 0.75, 1].map((frac) => {
                  const gy = height - padY - frac * (height - padY * 2 - 14);
                  return (
                    <line
                      key={frac}
                      x1={padX}
                      y1={gy}
                      x2={width - padX}
                      y2={gy}
                      stroke="rgba(255,255,255,0.08)"
                      strokeDasharray="3 4"
                    />
                  );
                })}

                {areaPath && <path d={areaPath} fill="url(#pulseFill)" />}
                {linePath && (
                  <path
                    d={linePath}
                    fill="none"
                    stroke="#5EEAD4"
                    strokeWidth="2.5"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                )}

                {points.map((pt, idx) => {
                  const showLabel =
                    points.length <= 10 ||
                    idx === 0 ||
                    idx === points.length - 1 ||
                    idx % Math.ceil(points.length / 7) === 0 ||
                    pt.is_anomaly;
                  return (
                    <g
                      key={pt.date}
                      className={pt.top_incident_id ? 'cursor-pointer' : undefined}
                      onClick={() => pt.top_incident_id && onSelectIncident(pt.top_incident_id)}
                    >
                      {pt.is_anomaly && (
                        <circle
                          cx={pt.x}
                          cy={pt.y}
                          r={9}
                          fill="#F43F5E"
                          className="pulse-ring"
                        />
                      )}
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r={pt.is_anomaly ? 5.5 : 3.5}
                        fill={pt.is_anomaly ? '#F43F5E' : '#99F6E4'}
                        stroke="#07171C"
                        strokeWidth="1.5"
                      >
                        <title>
                          {`${pt.date}: ${pt.total_appeals} обращ. (z=${pt.z_score})${
                            pt.top_incident_title ? ` — ${pt.top_incident_title}` : ''
                          }`}
                        </title>
                      </circle>
                      {pt.is_anomaly && (
                        <text
                          x={pt.x}
                          y={Math.max(13, pt.y - 11)}
                          textAnchor="middle"
                          fill="#FDA4AF"
                          fontSize="11"
                          fontWeight="700"
                          fontFamily="JetBrains Mono, monospace"
                        >
                          {pt.total_appeals}
                        </text>
                      )}
                      {showLabel && (
                        <text
                          x={pt.x}
                          y={height - 5}
                          textAnchor="middle"
                          fill="rgba(203,230,224,0.75)"
                          fontSize="10"
                          fontFamily="JetBrains Mono, monospace"
                        >
                          {pt.date.slice(5)}
                        </text>
                      )}
                    </g>
                  );
                })}
              </svg>
            </div>

            {anomalies.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {anomalies.map((an) => (
                  <button
                    key={an.date}
                    type="button"
                    onClick={() => an.top_incident_id && onSelectIncident(an.top_incident_id)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-500/20 px-2.5 py-1 text-left text-xs text-rose-100 ring-1 ring-rose-400/40 transition hover:bg-rose-500/30"
                  >
                    <span className="h-2 w-2 rounded-full bg-rose-400" />
                    <span className="font-mono">{an.date.slice(5)}</span>
                    <span>· {an.total_appeals} сигналов</span>
                    {an.top_incident_title && (
                      <span className="hidden max-w-[230px] truncate text-rose-200 sm:inline">
                        ({an.top_incident_title})
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
};

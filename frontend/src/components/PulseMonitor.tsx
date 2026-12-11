import React from 'react';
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
  const width = 920;
  const height = 168;
  const padX = 24;
  const padY = 24;

  const maxCount = Math.max(1, ...pulse.map((p) => p.total_appeals));
  const points = pulse.map((p, i) => {
    const x =
      pulse.length > 1
        ? padX + (i / (pulse.length - 1)) * (width - padX * 2)
        : width / 2;
    const norm = p.total_appeals / maxCount;
    const y = height - padY - norm * (height - padY * 2 - 12);
    return { ...p, x, y };
  });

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
    <section className="relative overflow-hidden rounded-xl bg-ink-900 text-white">
      {/* Архитектурный радар-мотив в духе титульного слайда кейса */}
      <svg
        aria-hidden="true"
        className="pointer-events-none absolute -right-28 -top-28 h-96 w-96 opacity-[0.12]"
        viewBox="0 0 360 360"
      >
        {[64, 104, 144, 180].map((r) => (
          <circle
            key={r}
            cx="180"
            cy="180"
            r={r}
            fill="none"
            stroke="#88E5D7"
            strokeWidth="0.9"
          />
        ))}
        <line x1="180" y1="0" x2="180" y2="360" stroke="#88E5D7" strokeWidth="0.5" />
        <line x1="0" y1="180" x2="360" y2="180" stroke="#88E5D7" strokeWidth="0.5" />
      </svg>

      {/* Верхняя полоса телеметрии */}
      <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-4 py-3.5 sm:gap-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-2 sm:gap-3">
          <span className="flex shrink-0 items-center gap-2 text-xs font-medium text-teal-200">
            <span className="live-blink h-2 w-2 rounded-full bg-emerald-400" />
            Телеметрия ЧГУ
          </span>
          <span className="shrink-0 text-white/20">/</span>
          <span className="min-w-0 truncate font-mono text-xs text-white/75">{datasetName}</span>
        </div>

        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-[11px] text-white/70">
          <span>
            Щит ПДн: <strong className="text-emerald-300">{summary.pii_total_redacted}</strong> скрыто
          </span>
          <span>
            Время: <strong className="text-white">{summary.processing_seconds} с</strong>{' '}
            <span className="text-white/45">(вручную ~{manualHours} ч)</span>
          </span>
        </div>
      </div>

      {/* Метрики с тонкими разделителями (вместо однотипных карточек) */}
      <div className="relative grid grid-cols-2 divide-x divide-y divide-white/10 border-b border-white/10 sm:grid-cols-4 sm:divide-y-0">
        <StatCell value={String(summary.total_appeals)} label="Обращений" />
        <StatCell
          value={String(summary.total_incidents)}
          label="Групп проблем"
          sub={summary.systemic_incidents > 0 ? `${summary.systemic_incidents} системных` : undefined}
          accent
        />
        <StatCell value={String(summary.largest_incident_size)} label="Крупнейший очаг" />
        <StatCell
          value={String(summary.recovered_locations_count)}
          label="Локаций из текста"
          sub="при пустых полях"
        />
      </div>

      {/* Минималистичный осциллограф «Пульс университета» */}
      {points.length > 0 && (
        <div className="relative px-4 pb-4 pt-3 sm:px-6">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-white/60">
              Динамика сигналов по дням — нажмите на красный маркер всплеска
            </span>
            {anomalies.length > 0 ? (
              <span className="font-mono text-[11px] text-rose-300">
                ● Всплесков: {anomalies.length}
              </span>
            ) : (
              <span className="font-mono text-[11px] text-emerald-300/80">● Ровный фон</span>
            )}
          </div>

          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="h-32 w-full sm:h-40"
            role="img"
            aria-label="График пульса обращений по дням"
          >
            <defs>
              <linearGradient id="minimalPulseGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#14B8A6" stopOpacity="0.22" />
                <stop offset="100%" stopColor="#14B8A6" stopOpacity="0.0" />
              </linearGradient>
            </defs>

            {[0.33, 0.66, 1].map((f) => {
              const gy = height - padY - f * (height - padY * 2 - 12);
              return (
                <line
                  key={f}
                  x1={padX}
                  y1={gy}
                  x2={width - padX}
                  y2={gy}
                  stroke="rgba(255,255,255,0.07)"
                  strokeWidth="1"
                />
              );
            })}

            {areaPath && <path d={areaPath} fill="url(#minimalPulseGrad)" />}
            {linePath && (
              <path
                d={linePath}
                fill="none"
                stroke="#4FD1C5"
                strokeWidth="2"
                strokeLinejoin="miter"
                strokeLinecap="square"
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
                    <circle cx={pt.x} cy={pt.y} r={8.5} fill="#E05252" className="pulse-ring" />
                  )}
                  <circle
                    cx={pt.x}
                    cy={pt.y}
                    r={pt.is_anomaly ? 4.8 : 2.8}
                    fill={pt.is_anomaly ? '#EF5350' : '#A7F3D0'}
                    stroke="#071A20"
                    strokeWidth="1.5"
                  >
                    <title>
                      {`${pt.date}: ${pt.total_appeals} обращ.${
                        pt.top_incident_title ? ` — ${pt.top_incident_title}` : ''
                      }`}
                    </title>
                  </circle>
                  {pt.is_anomaly && (
                    <text
                      x={pt.x}
                      y={Math.max(13, pt.y - 11)}
                      textAnchor="middle"
                      fill="#FCA5A5"
                      fontSize="11"
                      fontWeight="600"
                      fontFamily="JetBrains Mono, monospace"
                    >
                      {pt.total_appeals}
                    </text>
                  )}
                  {showLabel && (
                    <text
                      x={pt.x}
                      y={height - 6}
                      textAnchor="middle"
                      fill="rgba(255,255,255,0.45)"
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

          {anomalies.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-2">
              {anomalies.map((an) => (
                <button
                  key={an.date}
                  type="button"
                  onClick={() => an.top_incident_id && onSelectIncident(an.top_incident_id)}
                  className="inline-flex items-center gap-2 border border-rose-400/35 bg-rose-500/10 px-2.5 py-1 text-xs text-rose-100 transition hover:bg-rose-500/20"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
                  <span className="font-mono">{an.date.slice(5)}</span>
                  <span className="text-white/80">{an.total_appeals} обращ.</span>
                  {an.top_incident_title && (
                    <span className="hidden max-w-[260px] truncate text-white/60 sm:inline">
                      — {an.top_incident_title}
                    </span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
};

const StatCell: React.FC<{
  value: string;
  label: string;
  sub?: string;
  accent?: boolean;
}> = ({ value, label, sub, accent }) => (
  <div className="px-5 py-4 sm:px-6">
    <div
      className={`font-display text-2xl font-bold tabular-nums leading-none sm:text-3xl ${
        accent ? 'text-teal-300' : 'text-white'
      }`}
    >
      {value}
    </div>
    <div className="mt-1.5 text-xs text-white/65">{label}</div>
    {sub && <div className="mt-0.5 font-mono text-[10px] text-teal-300/75">{sub}</div>}
  </div>
);

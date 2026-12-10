import React, { useState } from 'react';
import { CheckCircle2, Gauge, Loader2, Play, ShieldAlert, Timer } from 'lucide-react';
import { api } from '../api';
import type { EvaluationReport } from '../types';

export const EvalLabTab: React.FC = () => {
  const [dataset, setDataset] = useState<'holdout' | 'demo'>('holdout');
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runEval = async (target: 'holdout' | 'demo') => {
    setDataset(target);
    setLoading(true);
    setError(null);
    try {
      const rep = await api.runEvaluation(target);
      setReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка запуска оценки');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="space-y-4">
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-100 text-mint-600">
              <Gauge className="h-5 w-5" />
            </span>
            <div>
              <h2 className="font-display text-base font-bold text-petrol-950">
                Лаборатория проверки качества и надёжности ИИ
              </h2>
              <p className="text-xs text-slate-500">
                Сверка классификации, кластеризации, 4 стресс-тестов и экономии времени на размеченных данных
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => runEval('holdout')}
              className={`inline-flex min-h-[40px] items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                dataset === 'holdout'
                  ? 'bg-petrol-900 text-white'
                  : 'border border-slate-200 bg-white text-petrol-900 hover:bg-slate-50'
              }`}
            >
              {loading && dataset === 'holdout' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Проверить Holdout (150 новых)
            </button>

            <button
              type="button"
              disabled={loading}
              onClick={() => runEval('demo')}
              className={`inline-flex min-h-[40px] items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                dataset === 'demo'
                  ? 'bg-petrol-900 text-white'
                  : 'border border-slate-200 bg-white text-petrol-900 hover:bg-slate-50'
              }`}
            >
              {loading && dataset === 'demo' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Проверить Demo (345)
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 rounded-xl bg-rose-50 p-3 text-xs text-rose-800 ring-1 ring-rose-200">
            {error}
          </div>
        )}

        {!report && !loading && (
          <div className="mt-4 rounded-xl bg-mint-50 p-6 text-center text-sm text-slate-600">
            Нажмите «Проверить Holdout (150 новых)», чтобы вживую измерить качество ИИ на незнакомом наборе обращений.
          </div>
        )}
      </div>

      {report && (
        <>
          {/* Главные метрики качества */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MetricTile
              label="Точность подразделений"
              value={`${(report.classification_accuracy * 100).toFixed(1)}%`}
              sub={`Macro-F1: ${(report.classification_macro_f1 * 100).toFixed(1)}%`}
            />
            <MetricTile
              label="Качество групп (ARI)"
              value={`${(report.clustering_ari * 100).toFixed(1)}%`}
              sub={`V-measure: ${(report.clustering_v_measure * 100).toFixed(1)}%`}
            />
            <MetricTile
              label="Попарная точность (F1)"
              value={`${(report.pairwise_f1 * 100).toFixed(1)}%`}
              sub={`P ${(report.pairwise_precision * 100).toFixed(0)}% · R ${(report.pairwise_recall * 100).toFixed(0)}%`}
            />
            <MetricTile
              label="Ложные склейки"
              value={`${(report.false_merge_rate * 100).toFixed(2)}%`}
              sub="Целевой порог ≤ 8%"
              highlight={report.false_merge_rate <= 0.08}
            />
          </div>

          {/* Эффект экономии времени */}
          <div className="rounded-2xl bg-petrol-900 p-4 text-white shadow-sm sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <Timer className="h-6 w-6 text-emerald-300" />
                <div>
                  <div className="text-xs text-mint-200/80">
                    Эффект автоматизации ({report.total_samples} обращений · {report.embedding_model})
                  </div>
                  <div className="font-display text-lg font-bold">
                    {report.processing_seconds} сек вместо ~{report.manual_estimate_minutes} мин вручную
                  </div>
                </div>
              </div>
              <div className="rounded-xl bg-mint-500/25 px-3.5 py-2 font-mono text-lg font-bold text-emerald-200 ring-1 ring-mint-500/40">
                ×{Math.round(report.speedup_factor)} быстрее
              </div>
            </div>
          </div>

          {/* 4 Стресс-теста надёжности */}
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
            <h3 className="font-display text-sm font-bold text-petrol-950">
              Стресс-тесты надёжности (Слайд 9 кейса)
            </h3>
            <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
              {report.stress_tests.map((st) => (
                <div
                  key={st.name}
                  className={`rounded-xl p-3.5 ring-1 ${
                    st.passed
                      ? 'bg-emerald-50/70 ring-emerald-200'
                      : 'bg-rose-50/70 ring-rose-200'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-bold text-petrol-950">
                      {st.passed ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      ) : (
                        <ShieldAlert className="h-4 w-4 text-rose-600" />
                      )}
                      {st.name}
                    </span>
                    <span className="font-mono text-xs font-bold text-petrol-900">
                      {(st.score * 100).toFixed(1)}%
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{st.details}</p>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </section>
  );
};

const MetricTile: React.FC<{
  label: string;
  value: string;
  sub: string;
  highlight?: boolean;
}> = ({ label, value, sub, highlight }) => (
  <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
    <div className="text-xs text-slate-500">{label}</div>
    <div
      className={`mt-1 font-mono text-2xl font-bold tabular-nums ${
        highlight ? 'text-emerald-700' : 'text-petrol-950'
      }`}
    >
      {value}
    </div>
    <div className="mt-1 text-[11px] text-slate-500">{sub}</div>
  </div>
);

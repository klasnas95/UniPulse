import React, { useState } from 'react';
import { Check, Loader2, Play, X } from 'lucide-react';
import { api } from '../api';
import type { EvaluationReport } from '../types';

export const EvalLabTab: React.FC = () => {
  const [dataset, setDataset] = useState<'new_100' | 'all'>('new_100');
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runEval = async (target: 'new_100' | 'all') => {
    setDataset(target);
    setLoading(true);
    setError(null);
    try {
      const rep = await api.runEvaluation(target);
      setReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка оценки');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="space-y-4">
      <div className="rounded-xl border border-paper-200 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-lg font-bold text-ink-950">
              Проверка качества и надёжности ИИ
            </h2>
            <p className="mt-0.5 text-xs text-ink-500">
              Честная сверка на размеченном наборе: точность служб, кластеризация, 4 стресс-теста и экономия времени
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => runEval('new_100')}
              className={`inline-flex min-h-[38px] items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                dataset === 'new_100'
                  ? 'bg-ink-900 text-white'
                  : 'border border-paper-200 bg-white text-ink-900 hover:bg-paper-50'
              }`}
            >
              {loading && dataset === 'new_100' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              100 новых
            </button>

            <button
              type="button"
              disabled={loading}
              onClick={() => runEval('all')}
              className={`inline-flex min-h-[38px] items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                dataset === 'all'
                  ? 'bg-ink-900 text-white'
                  : 'border border-paper-200 bg-white text-ink-900 hover:bg-paper-50'
              }`}
            >
              {loading && dataset === 'all' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Все (495)
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
            {error}
          </div>
        )}

        {!report && !loading && (
          <div className="mt-4 rounded-lg border border-paper-200 bg-paper-50 p-6 text-center text-sm text-ink-500">
            Нажмите «100 новых» для проверки на незнакомых обращениях или «Все (495)» для полного прогона.
          </div>
        )}
      </div>

      {report && (
        <>
          <div className="grid grid-cols-2 divide-x divide-y divide-paper-200 rounded-xl border border-paper-200 bg-white sm:grid-cols-4 sm:divide-y-0">
            <MetricCell
              label="Точность подразделений"
              value={`${(report.classification_accuracy * 100).toFixed(1)}%`}
              sub={`Macro-F1 ${(report.classification_macro_f1 * 100).toFixed(1)}%`}
            />
            <MetricCell
              label="Качество кластеров (ARI)"
              value={`${(report.clustering_ari * 100).toFixed(1)}%`}
              sub={`V-measure ${(report.clustering_v_measure * 100).toFixed(1)}%`}
            />
            <MetricCell
              label="Попарная точность (F1)"
              value={`${(report.pairwise_f1 * 100).toFixed(1)}%`}
              sub={`P ${(report.pairwise_precision * 100).toFixed(0)}% / R ${(report.pairwise_recall * 100).toFixed(0)}%`}
            />
            <MetricCell
              label="Ложные склейки"
              value={`${(report.false_merge_rate * 100).toFixed(2)}%`}
              sub="Порог ≤ 8%"
              good={report.false_merge_rate <= 0.08}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl bg-ink-900 px-5 py-4 text-white">
            <div>
              <div className="font-mono text-[11px] text-white/55">
                {report.dataset_name} · {report.total_samples} обращений · {report.embedding_model}
              </div>
              <div className="mt-0.5 font-display text-lg font-bold">
                {report.processing_seconds} с вместо ~{report.manual_estimate_minutes} мин вручную
              </div>
            </div>
            <div className="font-mono text-xl font-bold text-teal-300">
              ×{Math.round(report.speedup_factor)} быстрее
            </div>
          </div>

          <div className="rounded-xl border border-paper-200 bg-white">
            <div className="border-b border-paper-200 px-5 py-3 text-xs font-semibold text-ink-900">
              Стресс-тесты надёжности
            </div>
            <div className="divide-y divide-paper-200">
              {report.stress_tests.map((st) => (
                <div key={st.name} className="flex items-start justify-between gap-4 px-5 py-3.5">
                  <div className="flex items-start gap-2.5">
                    <span
                      className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full ${
                        st.passed ? 'bg-signal-500 text-white' : 'bg-signal-alert text-white'
                      }`}
                    >
                      {st.passed ? <Check className="h-3 w-3" /> : <X className="h-3 w-3" />}
                    </span>
                    <div>
                      <div className="text-xs font-semibold text-ink-950">{st.name}</div>
                      <p className="mt-0.5 text-xs text-ink-500">{st.details}</p>
                    </div>
                  </div>
                  <span className="shrink-0 font-mono text-xs font-bold text-ink-900">
                    {(st.score * 100).toFixed(1)}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </section>
  );
};

const MetricCell: React.FC<{
  label: string;
  value: string;
  sub: string;
  good?: boolean;
}> = ({ label, value, sub, good }) => (
  <div className="p-4 sm:p-5">
    <div className="text-xs text-ink-500">{label}</div>
    <div
      className={`mt-1.5 font-display text-2xl font-bold tabular-nums ${
        good ? 'text-signal-600' : 'text-ink-950'
      }`}
    >
      {value}
    </div>
    <div className="mt-1 font-mono text-[11px] text-ink-400">{sub}</div>
  </div>
);

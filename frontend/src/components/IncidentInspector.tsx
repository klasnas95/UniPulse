import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  GitMerge,
  Loader2,
  MapPin,
  MessageSquare,
  Send,
  Shield,
  Sparkles,
  Unlink,
  XCircle,
} from 'lucide-react';
import type { AppealRecord, Department, IncidentCard } from '../types';

interface Props {
  card: IncidentCard;
  allAppealsById: Map<string, AppealRecord>;
  departments: Department[];
  otherIncidents: IncidentCard[];
  onUpdate: (
    incidentId: string,
    payload: { status?: IncidentCard['status']; department?: string; operator_note?: string },
  ) => Promise<void>;
  onEnrich: (incidentId: string) => Promise<void>;
  onDetach: (incidentId: string, appealId: string) => Promise<void>;
  onMerge: (sourceId: string, targetId: string) => Promise<void>;
}

const SEVERITY_META: Record<IncidentCard['severity'], { label: string; cls: string }> = {
  critical: { label: 'Критический', cls: 'bg-rose-100 text-rose-900' },
  high: { label: 'Высокий', cls: 'bg-amber-100 text-amber-900' },
  medium: { label: 'Средний', cls: 'bg-mint-100 text-petrol-900' },
  low: { label: 'Низкий', cls: 'bg-slate-100 text-slate-700' },
};

const STATUS_META: Record<IncidentCard['status'], { label: string; cls: string }> = {
  new: { label: 'Требует проверки', cls: 'bg-amber-50 text-amber-900 ring-1 ring-amber-200' },
  confirmed: { label: 'Подтверждено', cls: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200' },
  routed: { label: 'Передано в службу', cls: 'bg-sky-50 text-sky-800 ring-1 ring-sky-200' },
  rejected: { label: 'Отклонено', cls: 'bg-slate-100 text-slate-600 ring-1 ring-slate-200' },
};

const SCOPE_LABELS: Record<IncidentCard['scope'], string> = {
  campus_systemic: 'Системный сбой вуза',
  building_systemic: 'Сбой по корпусу',
  local: 'Локальный инцидент',
};

function highlightTerms(text: string, terms: string[]): React.ReactNode {
  if (!terms.length) return text;
  const escaped = terms
    .filter((t) => t.length >= 3)
    .slice(0, 6)
    .map((t) => t.slice(0, Math.max(3, t.length - 1)).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (!escaped.length) return text;
  const regex = new RegExp(`((?:${escaped.join('|')})[а-яёa-z0-9]*)`, 'gi');
  const parts = text.split(regex);
  return parts.map((part, idx) =>
    idx % 2 === 1 ? (
      <mark key={idx} className="rounded bg-mint-200/85 px-0.5 text-petrol-950">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export const IncidentInspector: React.FC<Props> = ({
  card,
  allAppealsById,
  departments,
  otherIncidents,
  onUpdate,
  onEnrich,
  onDetach,
  onMerge,
}) => {
  const [busy, setBusy] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [showMerge, setShowMerge] = useState(false);
  const [mergeTarget, setMergeTarget] = useState('');
  const [note, setNote] = useState(card.operator_note || '');

  useEffect(() => {
    setNote(card.operator_note || '');
    setShowMerge(false);
    setMergeTarget('');
  }, [card.incident_id, card.operator_note]);

  const sev = SEVERITY_META[card.severity];
  const st = STATUS_META[card.status];
  const locationText = [
    card.building,
    card.room ? (/^\d/.test(card.room) ? `ауд. ${card.room}` : card.room) : null,
  ]
    .filter(Boolean)
    .join(', ');

  const linkedAppeals = card.appeal_ids
    .map((id) => allAppealsById.get(id))
    .filter((a): a is AppealRecord => Boolean(a));

  const sampleFlow = linkedAppeals.slice(0, 3);
  const isLlmGenerated = !card.generation_mode.startsWith('extractive');

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };

  const handleEnrich = async () => {
    setEnriching(true);
    try {
      await onEnrich(card.incident_id);
    } finally {
      setEnriching(false);
    }
  };

  return (
    <article
      id={`incident-${card.incident_id}`}
      className="rounded-2xl border border-slate-200/90 bg-white shadow-sm"
    >
      {/* Шапка инспектора */}
      <div className="border-b border-slate-100 p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="font-mono font-bold text-petrol-900">{card.incident_id}</span>
            <span className={`rounded-full px-2.5 py-0.5 font-semibold ${sev.cls}`}>{sev.label}</span>
            <span className="rounded-full bg-petrol-900/5 px-2.5 py-0.5 font-medium text-petrol-800">
              {SCOPE_LABELS[card.scope]}
            </span>
            <span className={`rounded-full px-2.5 py-0.5 font-medium ${st.cls}`}>{st.label}</span>
          </div>

          <button
            type="button"
            disabled={enriching}
            onClick={handleEnrich}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-xl bg-petrol-900 px-3 py-1.5 text-xs font-semibold text-mint-100 transition hover:bg-petrol-800 disabled:opacity-50"
          >
            {enriching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-mint-200" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 text-mint-200" />
            )}
            {isLlmGenerated ? 'Обновить разбор ИИ' : 'Разобрать через ИИ (LLM)'}
          </button>
        </div>

        <h2 className="mt-3 font-display text-lg font-bold leading-snug text-petrol-950 sm:text-xl">
          {card.title}
        </h2>

        <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1 font-semibold text-petrol-900">
            <Building2 className="h-3.5 w-3.5 text-mint-600" />
            {card.department}
          </span>
          {locationText && (
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-slate-400" />
              {locationText}
            </span>
          )}
          <span className="font-mono text-slate-500">
            {card.date_first === card.date_last ? card.date_first : `${card.date_first} — ${card.date_last}`}
          </span>
          <span className="font-mono font-semibold text-petrol-900">
            {card.appeals_count} сигналов
          </span>
          {card.pii_redacted_in_cluster > 0 && (
            <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
              <Shield className="h-3.5 w-3.5" />
              Скрыто ПДн: {card.pii_redacted_in_cluster}
            </span>
          )}
        </div>
      </div>

      {/* Тело инспектора */}
      <div className="space-y-4 p-4 sm:p-5">
        {/* Суть и рекомендация */}
        <p className="text-sm leading-relaxed text-slate-800">{card.summary}</p>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl bg-mint-100/75 p-3.5">
            <div className="text-xs font-semibold text-petrol-800">Следующий шаг</div>
            <div className="mt-1 text-sm font-bold text-petrol-950">{card.next_step}</div>
            <p className="mt-1 text-xs leading-relaxed text-slate-700">{card.recommended_action}</p>
          </div>

          <div className="rounded-xl bg-amber-50 p-3.5 ring-1 ring-amber-200/80">
            <div className="flex items-center gap-1.5 text-xs font-bold text-amber-950">
              <AlertCircle className="h-3.5 w-3.5 text-amber-700" />
              Гипотеза ИИ · уверенность {Math.round(card.confidence * 100)}%
            </div>
            <p className="mt-1 text-xs leading-relaxed text-amber-950/90">
              {card.evidence.explanation_ru}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-amber-900/80">
              <span className="rounded-md bg-amber-200/60 px-2 py-0.5 font-mono font-medium">
                {card.generation_mode}
              </span>
              {card.hallucination_check_passed && <span>ID источников проверены</span>}
            </div>
          </div>
        </div>

        {/* Визуальная схема связей (Слайд 4 кейса: «Один инцидент — разные формулировки») */}
        {sampleFlow.length >= 2 && (
          <div className="rounded-xl bg-mint-50/90 p-3.5 ring-1 ring-mint-200/80">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-petrol-900">
                Как ИИ связал разные формулировки в одну гипотезу
              </span>
              <span className="font-mono text-[11px] font-semibold text-mint-600">
                Сходство {Math.round(card.evidence.avg_semantic_similarity * 100)}%
              </span>
            </div>

            <div className="grid items-center gap-2.5 md:grid-cols-12">
              <div className="space-y-1.5 md:col-span-7">
                {sampleFlow.map((a, idx) => (
                  <div
                    key={a.id}
                    className="flex items-start gap-2 rounded-lg bg-white px-2.5 py-2 text-xs ring-1 ring-slate-200/80"
                  >
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-mint-100 font-mono text-[10px] font-bold text-petrol-900">
                      0{idx + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <span className="font-mono text-[10px] font-semibold text-slate-500">
                        {a.id} · {a.date}
                      </span>
                      <p className="mt-0.5 line-clamp-2 text-slate-800">
                        «{highlightTerms(a.text_masked, card.evidence.shared_terms)}»
                      </p>
                    </div>
                  </div>
                ))}
              </div>

              {/* Соединительные линии (десктоп) */}
              <div className="hidden md:col-span-1 md:flex md:justify-center">
                <svg viewBox="0 0 40 120" className="h-28 w-10 text-mint-600" aria-hidden="true">
                  <path d="M 0 18 C 20 18, 20 60, 40 60" fill="none" stroke="currentColor" strokeWidth="2" />
                  <path d="M 0 60 L 40 60" fill="none" stroke="currentColor" strokeWidth="2" />
                  <path d="M 0 102 C 20 102, 20 60, 40 60" fill="none" stroke="currentColor" strokeWidth="2" />
                  <polygon points="35,55 40,60 35,65" fill="currentColor" />
                </svg>
              </div>

              {/* Результирующий блок гипотезы */}
              <div className="rounded-xl bg-petrol-900 p-3.5 text-white md:col-span-4">
                <div className="text-[11px] font-medium text-mint-200">Возможная связь</div>
                <div className="mt-1 font-display text-sm font-bold leading-snug">
                  {card.title}
                </div>
                <div className="mt-2 font-mono text-xs text-emerald-300">
                  {card.appeals_count} связанных обращений
                </div>
                <div className="mt-1 text-[11px] text-mint-100/80">
                  Проверка: {card.department}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Метрики объяснимости */}
        <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <div className="rounded-xl bg-slate-50 p-2.5">
            <div className="text-slate-500">Сходство смысла</div>
            <div className="mt-0.5 font-mono text-sm font-bold tabular-nums text-petrol-950">
              {Math.round(card.evidence.avg_semantic_similarity * 100)}%
            </div>
          </div>
          <div className="rounded-xl bg-slate-50 p-2.5">
            <div className="text-slate-500">Локаций из текста</div>
            <div className="mt-0.5 font-mono text-sm font-bold tabular-nums text-petrol-950">
              {card.evidence.recovered_locations_count}
            </div>
          </div>
          <div className="rounded-xl bg-slate-50 p-2.5">
            <div className="text-slate-500">Окно времени</div>
            <div className="mt-0.5 font-mono text-sm font-bold tabular-nums text-petrol-950">
              {card.evidence.date_span_days} дн.
            </div>
          </div>
          <div className="rounded-xl bg-slate-50 p-2.5">
            <div className="text-slate-500">Общие объекты</div>
            <div className="mt-0.5 truncate font-semibold text-petrol-950">
              {card.evidence.shared_services.join(', ') || card.category}
            </div>
          </div>
        </div>

        {/* Панель проверки человеком (Human-in-the-Loop) */}
        <div className="space-y-3 border-t border-slate-100 pt-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'confirmed' }))}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl bg-mint-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-mint-500 disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Подтвердить
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'routed' }))}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl bg-petrol-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-petrol-800 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              Передать в службу
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'rejected' }))}
              className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-200 disabled:opacity-50"
            >
              <XCircle className="h-3.5 w-3.5" />
              Отклонить
            </button>

            {otherIncidents.length > 0 && (
              <button
                type="button"
                disabled={busy}
                onClick={() => setShowMerge((v) => !v)}
                className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
              >
                <GitMerge className="h-3.5 w-3.5" />
                Объединить
              </button>
            )}
          </div>

          {/* Смена службы и заметка оператора */}
          <div className="grid gap-2 sm:grid-cols-2">
            <select
              value={card.department}
              disabled={busy}
              onChange={(e) =>
                runAction(() => onUpdate(card.incident_id, { department: e.target.value }))
              }
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-petrol-950"
            >
              {departments.map((d) => (
                <option key={d.department_id} value={d.name}>
                  Служба: {d.name}
                </option>
              ))}
            </select>

            <div className="flex gap-1.5">
              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Заметка сотрудника (попадёт в PDF/CSV)..."
                className="min-w-0 flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs focus:border-mint-500 focus:bg-white focus:outline-none"
              />
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  runAction(() => onUpdate(card.incident_id, { operator_note: note.trim() }))
                }
                title="Сохранить заметку"
                className="rounded-xl border border-slate-200 bg-white px-2.5 text-xs font-semibold text-petrol-900 hover:bg-mint-50"
              >
                <MessageSquare className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {showMerge && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-2.5 ring-1 ring-slate-200">
              <select
                value={mergeTarget}
                onChange={(e) => setMergeTarget(e.target.value)}
                className="min-w-[180px] flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="">Выберите целевую карточку...</option>
                {otherIncidents.map((inc) => (
                  <option key={inc.incident_id} value={inc.incident_id}>
                    [{inc.incident_id}] {inc.title} ({inc.appeals_count})
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!mergeTarget || busy}
                onClick={() =>
                  runAction(async () => {
                    await onMerge(card.incident_id, mergeTarget);
                    setShowMerge(false);
                  })
                }
                className="rounded-lg bg-petrol-900 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
              >
                Слить
              </button>
            </div>
          )}
        </div>

        {/* Полный список исходных обращений с ID и откреплением */}
        <div className="space-y-2 border-t border-slate-100 pt-3.5">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="font-bold text-petrol-950">
              Исходные обращения ({linkedAppeals.length}) — очищены Щитом ПДн
            </span>
            <span className="text-[11px] text-slate-500">Нажмите иконку справа, чтобы открепить</span>
          </div>

          <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
            {linkedAppeals.map((a) => (
              <div
                key={a.id}
                className="flex items-start justify-between gap-2 rounded-xl bg-slate-50/90 p-2.5 text-xs ring-1 ring-slate-200/70"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                    <span className="font-mono font-semibold text-petrol-900">{a.id}</span>
                    <span>{a.date}</span>
                    {a.channel === 'telegram' && (
                      <span className="rounded bg-sky-100 px-1.5 py-0.5 font-medium text-sky-900">
                        Telegram
                      </span>
                    )}
                    {a.channel === 'web' && (
                      <span className="rounded bg-emerald-100 px-1.5 py-0.5 font-medium text-emerald-900">
                        Живая подача
                      </span>
                    )}
                    {(a.entities.building_source === 'text' || a.entities.room_source === 'text') && (
                      <span className="rounded bg-mint-100 px-1.5 py-0.5 text-petrol-900">
                        Локация из текста
                      </span>
                    )}
                    {a.pii_count > 0 && (
                      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-800">
                        Скрыто ПДн: {a.pii_count}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 leading-relaxed text-slate-800">
                    {highlightTerms(a.text_masked, card.evidence.shared_terms)}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={busy}
                  title="Открепить обращение от этой карточки"
                  onClick={() => runAction(() => onDetach(card.incident_id, a.id))}
                  className="shrink-0 rounded-lg border border-slate-200 bg-white p-1.5 text-slate-500 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
                >
                  <Unlink className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </article>
  );
};

import React, { useState } from 'react';
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  GitMerge,
  MapPin,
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
  highlighted: boolean;
  onUpdate: (
    incidentId: string,
    payload: { status?: IncidentCard['status']; department?: string; operator_note?: string },
  ) => Promise<void>;
  onDetach: (incidentId: string, appealId: string) => Promise<void>;
  onMerge: (sourceId: string, targetId: string) => Promise<void>;
}

const SEVERITY_META: Record<IncidentCard['severity'], { label: string; cls: string; border: string }> = {
  critical: {
    label: 'Критический',
    cls: 'bg-rose-50 text-rose-800 ring-rose-200',
    border: 'border-l-rose-500',
  },
  high: {
    label: 'Высокий',
    cls: 'bg-amber-50 text-amber-800 ring-amber-200',
    border: 'border-l-amber-500',
  },
  medium: {
    label: 'Средний',
    cls: 'bg-teal-50 text-teal-800 ring-teal-200',
    border: 'border-l-mint-500',
  },
  low: {
    label: 'Низкий',
    cls: 'bg-slate-100 text-slate-700 ring-slate-200',
    border: 'border-l-slate-400',
  },
};

const STATUS_META: Record<IncidentCard['status'], { label: string; cls: string }> = {
  new: { label: 'Требует проверки', cls: 'bg-amber-50 text-amber-900 ring-amber-200' },
  confirmed: { label: 'Подтверждено', cls: 'bg-emerald-50 text-emerald-800 ring-emerald-200' },
  routed: { label: 'Передано в службу', cls: 'bg-sky-50 text-sky-800 ring-sky-200' },
  rejected: { label: 'Отклонено', cls: 'bg-slate-100 text-slate-600 ring-slate-200' },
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
      <mark key={idx} className="rounded bg-mint-200/80 px-0.5 text-petrol-950">
        {part}
      </mark>
    ) : (
      part
    ),
  );
}

export const IncidentCardItem: React.FC<Props> = ({
  card,
  allAppealsById,
  departments,
  otherIncidents,
  highlighted,
  onUpdate,
  onDetach,
  onMerge,
}) => {
  const [expanded, setExpanded] = useState(highlighted);
  const [showMerge, setShowMerge] = useState(false);
  const [mergeTarget, setMergeTarget] = useState('');
  const [busy, setBusy] = useState(false);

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

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };

  return (
    <article
      id={`incident-${card.incident_id}`}
      className={`rounded-2xl border border-slate-200/90 border-l-4 ${sev.border} bg-white p-4 shadow-sm transition ${
        highlighted ? 'ring-2 ring-mint-500' : ''
      } ${card.status === 'rejected' ? 'opacity-65' : ''}`}
    >
      {/* Верхние метки */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="font-mono font-semibold text-petrol-800">{card.incident_id}</span>
          <span className={`rounded-full px-2.5 py-0.5 font-medium ring-1 ${sev.cls}`}>
            {sev.label}
          </span>
          <span className="rounded-full bg-petrol-900/5 px-2.5 py-0.5 font-medium text-petrol-800">
            {SCOPE_LABELS[card.scope]}
          </span>
          <span className={`rounded-full px-2.5 py-0.5 font-medium ring-1 ${st.cls}`}>
            {st.label}
          </span>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500">
          <span className="rounded-lg bg-mint-100 px-2.5 py-1 font-mono font-semibold text-petrol-900">
            {card.appeals_count} обращ.
          </span>
        </div>
      </div>

      {/* Заголовок и метаданные */}
      <h3 className="mt-2.5 font-display text-base font-bold leading-snug text-petrol-950 sm:text-lg">
        {card.title}
      </h3>

      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1 font-medium text-petrol-800">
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
        {card.pii_redacted_in_cluster > 0 && (
          <span className="inline-flex items-center gap-1 text-emerald-700">
            <Shield className="h-3.5 w-3.5" />
            Скрыто ПДн: {card.pii_redacted_in_cluster}
          </span>
        )}
      </div>

      {/* Суть + Следующий шаг */}
      <p className="mt-3 text-sm leading-relaxed text-slate-700">{card.summary}</p>

      <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
        <div className="rounded-xl bg-mint-100/75 p-3 ring-1 ring-mint-200">
          <div className="text-xs font-semibold text-petrol-800">Следующий шаг</div>
          <div className="mt-0.5 text-sm font-semibold text-petrol-950">{card.next_step}</div>
          <p className="mt-1 text-xs leading-relaxed text-slate-700">{card.recommended_action}</p>
        </div>

        <div className="rounded-xl bg-amber-50/85 p-3 ring-1 ring-amber-200/80">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-900">
            <AlertCircle className="h-3.5 w-3.5" />
            Гипотеза ИИ · уверенность {Math.round(card.confidence * 100)}%
          </div>
          <p className="mt-1 text-xs leading-relaxed text-amber-900/90">
            {card.evidence.explanation_ru}
          </p>
          <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-amber-800/80">
            <Sparkles className="h-3 w-3" />
            Режим: <span className="font-mono">{card.generation_mode}</span>
            {card.hallucination_check_passed && ' · ID проверены'}
          </div>
        </div>
      </div>

      {/* Кнопки проверки человеком (Human-in-the-Loop) */}
      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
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

        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="ml-auto inline-flex min-h-[38px] items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs font-semibold text-mint-600 transition hover:bg-mint-50"
        >
          {expanded ? 'Скрыть доказательства' : `Почему объединено (${card.appeals_count})`}
          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </button>
      </div>

      {/* Панель объединения с другой карточкой */}
      {showMerge && (
        <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-2.5 ring-1 ring-slate-200">
          <select
            value={mergeTarget}
            onChange={(e) => setMergeTarget(e.target.value)}
            className="min-w-[200px] flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
          >
            <option value="">Выберите карточку для объединения...</option>
            {otherIncidents.map((inc) => (
              <option key={inc.incident_id} value={inc.incident_id}>
                [{inc.incident_id}] {inc.title} ({inc.appeals_count} обращ.)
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
            Слить в выбранную
          </button>
        </div>
      )}

      {/* Раскрываемая панель «Почему объединено?» + исходные обращения с ID */}
      {expanded && (
        <div className="mt-3 space-y-3 border-t border-slate-200 pt-3">
          {/* Смена подразделения */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 p-2.5 text-xs">
            <span className="font-medium text-slate-700">Ответственное подразделение:</span>
            <select
              value={card.department}
              disabled={busy}
              onChange={(e) =>
                runAction(() => onUpdate(card.incident_id, { department: e.target.value }))
              }
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-petrol-900"
            >
              {departments.map((d) => (
                <option key={d.department_id} value={d.name}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>

          {/* Доказательства схожести */}
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <div className="rounded-lg bg-mint-50 p-2.5">
              <div className="text-slate-500">Сходство смысла</div>
              <div className="mt-0.5 font-mono text-sm font-bold text-petrol-900">
                {Math.round(card.evidence.avg_semantic_similarity * 100)}%
              </div>
            </div>
            <div className="rounded-lg bg-mint-50 p-2.5">
              <div className="text-slate-500">Восстановлено из текста</div>
              <div className="mt-0.5 font-mono text-sm font-bold text-petrol-900">
                {card.evidence.recovered_locations_count} локац.
              </div>
            </div>
            <div className="rounded-lg bg-mint-50 p-2.5">
              <div className="text-slate-500">Окно времени</div>
              <div className="mt-0.5 font-mono text-sm font-bold text-petrol-900">
                {card.evidence.date_span_days} дн.
              </div>
            </div>
            <div className="rounded-lg bg-mint-50 p-2.5">
              <div className="text-slate-500">Общие объекты</div>
              <div className="mt-0.5 truncate font-semibold text-petrol-900">
                {card.evidence.shared_services.join(', ') || card.category}
              </div>
            </div>
          </div>

          {card.evidence.shared_terms.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-slate-500">Общие ключевые слова:</span>
              {card.evidence.shared_terms.map((term) => (
                <span
                  key={term}
                  className="rounded-md bg-mint-100 px-2 py-0.5 font-medium text-petrol-900"
                >
                  {term}
                </span>
              ))}
            </div>
          )}

          {/* Список исходных обращений с ID и кнопкой «Открепить» */}
          <div className="space-y-2">
            <div className="text-xs font-semibold text-slate-700">
              Связанные обращения ({linkedAppeals.length}) — данные очищены от ПДн:
            </div>
            <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
              {linkedAppeals.map((a) => (
                <div
                  key={a.id}
                  className="flex items-start justify-between gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="font-mono font-semibold text-petrol-800">{a.id}</span>
                      <span>{a.date}</span>
                      {a.channel === 'telegram' && (
                        <span className="rounded bg-sky-100 px-1.5 py-0.5 font-medium text-sky-800">
                          Telegram
                        </span>
                      )}
                      {a.channel === 'web' && (
                        <span className="rounded bg-emerald-100 px-1.5 py-0.5 font-medium text-emerald-800">
                          Живая подача
                        </span>
                      )}
                      {(a.entities.building_source === 'text' || a.entities.room_source === 'text') && (
                        <span className="rounded bg-mint-100 px-1.5 py-0.5 text-petrol-800">
                          Локация из текста
                        </span>
                      )}
                      {a.pii_count > 0 && (
                        <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-700">
                          ПДн скрыто ({a.pii_count})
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
      )}
    </article>
  );
};

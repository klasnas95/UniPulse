import React, { useEffect, useState } from 'react';
import {
  Check,
  ExternalLink,
  GitMerge,
  Loader2,
  Send,
  Sparkles,
  Unlink,
  X,
} from 'lucide-react';
import type { AppealRecord, Department, IncidentCard } from '../types';

const ROLE_LABELS: Record<string, string> = {
  student: 'студент',
  teacher: 'преподаватель',
  staff: 'сотрудник',
};

const CHANNEL_LABELS: Record<string, string> = {
  telegram: 'Telegram',
  miniapp: 'Mini App',
  web: 'Веб-форма',
  web_form: 'веб-форма',
  mobile_form: 'моб. форма',
  email: 'почта',
  staff_intake: 'приёмная',
};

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

const SEV_LABELS: Record<IncidentCard['severity'], { label: string; dot: string }> = {
  critical: { label: 'Критично', dot: 'bg-signal-alert' },
  high: { label: 'Высокий', dot: 'bg-signal-warn' },
  medium: { label: 'Средний', dot: 'bg-signal-500' },
  low: { label: 'Низкий', dot: 'bg-ink-400' },
};

const STATUS_LABELS: Record<IncidentCard['status'], string> = {
  new: 'На проверке',
  confirmed: 'Подтверждено',
  routed: 'Передано в службу',
  rejected: 'Отклонено',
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
      <mark key={idx} className="bg-signal-100 px-0.5 text-ink-950">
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

  const sev = SEV_LABELS[card.severity];
  const deptObj = departments.find((d) => d.name === card.department);
  const deptSourceUrls = (deptObj?.source_url || '')
    .split(/[;\s]+/)
    .map((u) => u.trim())
    .filter((u) => u.startsWith('http://') || u.startsWith('https://'));
  const locationText = [
    card.building,
    card.room &&
    !(card.building && !/^\d/.test(card.room) && card.building.toLowerCase().includes(card.room.toLowerCase()))
      ? /^\d/.test(card.room)
        ? `ауд. ${card.room}`
        : card.room
      : null,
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
      className="rounded-xl border border-paper-200 bg-white"
    >
      {/* Строгая шапка досье */}
      <div className="border-b border-paper-200 p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
            <span className="font-mono font-semibold text-ink-900">{card.incident_id}</span>
            <span className="inline-flex items-center gap-1.5 font-medium text-ink-900">
              <span className={`h-2 w-2 rounded-full ${sev.dot}`} />
              {sev.label}
            </span>
            <span>{SCOPE_LABELS[card.scope]}</span>
            <span className="font-medium text-signal-600">{STATUS_LABELS[card.status]}</span>
          </div>

          <button
            type="button"
            disabled={enriching}
            onClick={handleEnrich}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-ink-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-ink-800 disabled:opacity-50"
          >
            {enriching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-300" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 text-teal-300" />
            )}
            {isLlmGenerated ? 'Обновить разбор ИИ' : 'Разобрать через ИИ'}
          </button>
        </div>

        <h2 className="mt-3 font-display text-xl font-bold leading-snug text-ink-950 sm:text-2xl">
          {card.title}
        </h2>

        <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs text-ink-500">
          <span className="font-sans font-medium text-ink-900">{card.department}</span>
          {locationText && <span>{locationText}</span>}
          <span>
            {card.date_first === card.date_last ? card.date_first : `${card.date_first} — ${card.date_last}`}
          </span>
          <span>{card.appeals_count} обращ.</span>
          {card.pii_redacted_in_cluster > 0 && (
            <span className="text-signal-600">ПДн скрыто: {card.pii_redacted_in_cluster}</span>
          )}
        </div>
      </div>

      {/* Суть проблемы */}
      <div className="border-b border-paper-200 px-5 py-4">
        <p className="max-w-[72ch] text-sm leading-relaxed text-ink-900">{card.summary}</p>
      </div>

      {/* 2 колонки с тонким разделителем: Следующий шаг | Гипотеза ИИ */}
      <div className="grid divide-y divide-paper-200 border-b border-paper-200 sm:grid-cols-2 sm:divide-x sm:divide-y-0">
        <div className="p-5">
          <div className="text-xs font-medium text-ink-400">Следующий шаг</div>
          <div className="mt-1 text-sm font-semibold text-ink-950">{card.next_step}</div>
          <p className="mt-1.5 text-xs leading-relaxed text-ink-500">{card.recommended_action}</p>
          {(deptObj?.related_units || deptSourceUrls.length > 0) && (
            <div className="mt-3 space-y-1 border-t border-paper-200 pt-2.5 text-[11px] text-ink-500">
              {deptObj?.related_units && (
                <div>
                  <span className="font-medium text-ink-700">Смежные службы:</span>{' '}
                  {deptObj.related_units}
                </div>
              )}
              {deptSourceUrls.length > 0 && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  {deptSourceUrls.map((url, idx) => (
                    <a
                      key={url}
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-signal-600 hover:underline"
                    >
                      {idx === 0
                        ? `Профиль подразделения на chesu.ru (${deptObj?.department_id})`
                        : 'Структура ЧГУ'}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="bg-paper-50/70 p-5">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="font-medium text-signal-warn">Гипотеза ИИ — требует проверки</span>
            <span className="font-mono font-semibold text-ink-900">
              {Math.round(card.confidence * 100)}%
            </span>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-ink-700">
            {card.evidence.explanation_ru}
          </p>
          {card.evidence.causal_link_ru && (
            <p className="mt-2 border-t border-paper-200 pt-2 text-xs font-medium leading-relaxed text-signal-600">
              {card.evidence.causal_link_ru}
            </p>
          )}
          <div className="mt-2 font-mono text-[11px] text-ink-400">
            {card.generation_mode}
            {card.hallucination_check_passed ? ' · ID проверены' : ''}
          </div>
        </div>
      </div>

      {/* Архитектурная схема конвергенции сигналов (Слайд 4) */}
      {sampleFlow.length >= 2 && (
        <div className="dot-matrix border-b border-paper-200 p-5">
          <div className="mb-3 flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink-900">
              Схема связывания формулировок
            </span>
            <span className="font-mono text-[11px] text-signal-600">
              близость смысла {Math.round(card.evidence.avg_semantic_similarity * 100)}%
            </span>
          </div>

          <div className="grid items-center gap-3 md:grid-cols-12">
            <div className="space-y-2 md:col-span-7">
              {sampleFlow.map((a, idx) => (
                <div
                  key={a.id}
                  className="flex items-start gap-2.5 rounded-lg border border-paper-200 bg-white px-3 py-2 text-xs"
                >
                  <span className="font-mono text-[11px] font-semibold text-signal-600">
                    0{idx + 1}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="font-mono text-[10px] text-ink-400">
                      {a.id} · {a.date}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-ink-900">
                      «{highlightTerms(a.text_masked, card.evidence.shared_terms)}»
                    </p>
                  </div>
                </div>
              ))}
            </div>

            <div className="hidden md:col-span-1 md:flex md:justify-center">
              <svg viewBox="0 0 40 120" className="h-28 w-10 text-ink-900" aria-hidden="true">
                <path d="M 0 18 L 18 18 L 18 60 L 36 60" fill="none" stroke="currentColor" strokeWidth="1.4" />
                <path d="M 0 60 L 36 60" fill="none" stroke="currentColor" strokeWidth="1.4" />
                <path d="M 0 102 L 18 102 L 18 60 L 36 60" fill="none" stroke="currentColor" strokeWidth="1.4" />
                <circle cx="36" cy="60" r="3" fill="#0C8577" />
              </svg>
            </div>

            <div className="rounded-lg bg-ink-900 p-4 text-white md:col-span-4">
              <div className="font-mono text-[10px] text-teal-300">ВОЗМОЖНАЯ СВЯЗЬ</div>
              <div className="mt-1 font-display text-sm font-semibold leading-snug">
                {card.title}
              </div>
              <div className="mt-2.5 font-mono text-xs text-white/80">
                {card.appeals_count} связанных сигналов
              </div>
              <div className="mt-0.5 text-[11px] text-white/55">{card.department}</div>
            </div>
          </div>
        </div>
      )}

      {/* Компактная строка проверки оператором */}
      <div className="space-y-3 border-b border-paper-200 px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'confirmed' }))}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-signal-500 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-signal-600 disabled:opacity-50"
          >
            <Check className="h-3.5 w-3.5" />
            Подтвердить
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'routed' }))}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-ink-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            Передать в службу
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={() => runAction(() => onUpdate(card.incident_id, { status: 'rejected' }))}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1.5 text-xs font-medium text-ink-700 transition hover:bg-paper-50 disabled:opacity-50"
          >
            <X className="h-3.5 w-3.5" />
            Отклонить
          </button>

          {otherIncidents.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={() => setShowMerge((v) => !v)}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1.5 text-xs font-medium text-ink-700 transition hover:bg-paper-50"
            >
              <GitMerge className="h-3.5 w-3.5" />
              Объединить
            </button>
          )}
        </div>

        <div className="grid gap-2 sm:grid-cols-2">
          <select
            value={card.department}
            disabled={busy}
            onChange={(e) =>
              runAction(() => onUpdate(card.incident_id, { department: e.target.value }))
            }
            className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs font-medium text-ink-900 focus:border-ink-900 focus:bg-white focus:outline-none"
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
              placeholder="Комментарий сотрудника для PDF/CSV..."
              className="min-w-0 flex-1 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                runAction(() => onUpdate(card.incident_id, { operator_note: note.trim() }))
              }
              className="rounded-lg border border-paper-200 bg-white px-3 text-xs font-medium text-ink-900 hover:bg-paper-50"
            >
              Ок
            </button>
          </div>
        </div>

        {showMerge && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-paper-200 bg-paper-50 p-2.5">
            <select
              value={mergeTarget}
              onChange={(e) => setMergeTarget(e.target.value)}
              className="min-w-[180px] flex-1 rounded-md border border-paper-200 bg-white px-2.5 py-1.5 text-xs"
            >
              <option value="">Выберите целевую проблему...</option>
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
              className="rounded-md bg-ink-900 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40"
            >
              Слить
            </button>
          </div>
        )}
      </div>

      {/* Чистый реестр исходных обращений */}
      <div className="p-5">
        <div className="mb-2.5 flex items-center justify-between text-xs">
          <span className="font-semibold text-ink-900">
            Исходные обращения ({linkedAppeals.length})
          </span>
          <span className="font-mono text-[11px] text-ink-400">ПДн скрыты до анализа</span>
        </div>

        <div className="max-h-72 divide-y divide-paper-100 overflow-y-auto border-t border-paper-200">
          {linkedAppeals.map((a) => (
            <div key={a.id} className="flex items-start justify-between gap-3 py-2.5 text-xs">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 font-mono text-[11px] text-ink-400">
                  <span className="font-semibold text-ink-900">{a.id}</span>
                  <span>{a.date}</span>
                  {a.author_role && ROLE_LABELS[a.author_role] && (
                    <span className="font-sans text-ink-600">{ROLE_LABELS[a.author_role]}</span>
                  )}
                  {a.channel && CHANNEL_LABELS[a.channel] && (
                    <span className={a.channel === 'telegram' || a.channel === 'miniapp' || a.channel === 'web' ? 'text-signal-600' : 'text-ink-400'}>
                      {CHANNEL_LABELS[a.channel]}
                    </span>
                  )}
                  {(a.entities.building_source === 'text' || a.entities.room_source === 'text') && (
                    <span>локация из текста</span>
                  )}
                  {a.pii_count > 0 && <span className="text-signal-600">ПДн ×{a.pii_count}</span>}
                </div>
                <p className="mt-1 leading-relaxed text-ink-800">
                  {highlightTerms(a.text_masked, card.evidence.shared_terms)}
                </p>
              </div>

              <button
                type="button"
                disabled={busy}
                title="Открепить обращение от карточки"
                onClick={() => runAction(() => onDetach(card.incident_id, a.id))}
                className="shrink-0 rounded-md p-1.5 text-ink-400 transition hover:bg-paper-100 hover:text-signal-alert"
              >
                <Unlink className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>
    </article>
  );
};

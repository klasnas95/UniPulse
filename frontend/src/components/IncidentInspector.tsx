import React, { useEffect, useRef, useState } from 'react';
import { ExternalLink, Loader2 } from 'lucide-react';
import { api } from '../api';
import type { AppealRecord, Department, IncidentCard } from '../types';

const ROLE_LABELS: Record<string, string> = {
  student: 'студент',
  teacher: 'преподаватель',
  staff: 'сотрудник',
};

const CHANNEL_LABELS: Record<string, string> = {
  telegram: 'Telegram',
  telegram_voice: 'Telegram · голос',
  telegram_photo: 'Telegram · фото',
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
  onCardEnriched?: (updated: IncidentCard) => void;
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
  in_progress: 'Решается',
  resolved: 'Решена',
  rejected: 'Отклонено',
};

const SCOPE_LABELS: Record<IncidentCard['scope'], string> = {
  campus_systemic: 'Системный сбой вуза',
  building_systemic: 'Сбой по корпусу',
  local: 'Локальный инцидент',
};

function parseActionSteps(raw: string): { intro: string | null; steps: string[] } {
  const clean = (raw || '').trim();
  if (!clean) return { intro: null, steps: [] };
  // Разбиваем «1) ... 2) ...» или «1. ... 2. ...» (и переносы строк с пунктами) на отдельные шаги
  const normalized = clean
    .replace(/\r\n/g, '\n')
    .replace(/(^|\s)(\d{1,2})\)\s+/g, '\n$2) ')
    .replace(/(^|[.!?]\s+)(\d{1,2})\.\s+(?=[А-ЯЁA-Z])/g, '$1\n$2. ');
  const lines = normalized
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  const itemRe = /^(?:\d{1,2}[).]|[-•–])\s+/;
  const firstIdx = lines.findIndex((l) => itemRe.test(l));
  const numbered = lines.filter((l) => itemRe.test(l));
  if (numbered.length >= 2) {
    const intro = firstIdx > 0 ? lines.slice(0, firstIdx).join(' ') : null;
    const steps = lines
      .slice(Math.max(0, firstIdx))
      .map((l) => l.replace(itemRe, '').trim())
      .filter(Boolean);
    return { intro, steps };
  }
  return { intro: null, steps: lines.length >= 2 ? lines : [clean] };
}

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
  onCardEnriched,
}) => {
  const [enriching, setEnriching] = useState(false);
  const attemptedRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const key = `${card.incident_id}:${card.appeals_count}`;
    if (card.generation_mode !== 'extractive_fallback' || attemptedRef.current.has(key)) {
      setEnriching(false);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      attemptedRef.current.add(key);
      setEnriching(true);
      try {
        const updated = await api.enrichIncident(card.incident_id);
        if (!cancelled && updated.summary && updated.summary !== card.summary) {
          onCardEnriched?.(updated);
        }
      } catch {
        // оставляем мгновенную смысловую характеристику
      } finally {
        if (!cancelled) setEnriching(false);
      }
    }, 600);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [card.incident_id, card.appeals_count, card.generation_mode]);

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

  return (
    <article
      id={`incident-${card.incident_id}`}
      className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white"
    >
      {/* Строгая шапка досье (только чтение на главной странице) */}
      <div className="border-b border-paper-200 p-5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
          <span className="font-mono font-semibold text-ink-900">{card.incident_id}</span>
          <span className="inline-flex items-center gap-1.5 font-medium text-ink-900">
            <span className={`h-2 w-2 rounded-full ${sev.dot}`} />
            {sev.label}
          </span>
          <span>{SCOPE_LABELS[card.scope]}</span>
          <span
            className={`font-medium ${
              card.status === 'in_progress'
                ? 'text-signal-warn'
                : card.status === 'resolved'
                  ? 'text-signal-600'
                  : 'text-ink-700'
            }`}
          >
            {STATUS_LABELS[card.status]}
            {card.status === 'in_progress' && card.resolution_eta ? ` · до ${card.resolution_eta}` : ''}
          </span>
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

      {/* Общая характеристика ИИ + актуальный статус от службы */}
      <div className="border-b border-paper-200 px-5 py-4">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
            Общая характеристика ИИ
          </span>
          {enriching && (
            <span className="inline-flex items-center gap-1 text-[11px] text-signal-600">
              <Loader2 className="h-3 w-3 animate-spin" />
              ИИ уточняет…
            </span>
          )}
        </div>
        <p className="max-w-[72ch] text-sm leading-relaxed text-ink-900">{card.summary}</p>
        {(card.status === 'in_progress' || card.status === 'resolved') && (
          <div className="mt-3 rounded-lg border border-paper-200 bg-paper-50 px-3.5 py-2.5 text-xs text-ink-800">
            <div className="flex flex-wrap items-center gap-2 font-semibold text-ink-950">
              <span
                className={`h-2 w-2 rounded-full ${
                  card.status === 'in_progress' ? 'bg-signal-warn' : 'bg-signal-500'
                }`}
              />
              <span>
                {card.status === 'in_progress'
                  ? `Проблема решается${card.resolution_eta ? ` · ориентир — ${card.resolution_eta}` : ''}`
                  : 'Проблема решена'}
              </span>
            </div>
            <p className="mt-1 break-words text-ink-600">
              {card.public_status_message ||
                (card.status === 'in_progress'
                  ? `Знаем про «${card.title}» — «${card.department}» уже занимается устранением${
                      card.resolution_eta ? `, ориентир восстановления — ${card.resolution_eta}` : ''
                    }.`
                  : `Устранено подразделением «${card.department}».`)}
            </p>
          </div>
        )}
        {card.operator_note && (
          <div className="mt-2.5 text-xs text-ink-500">
            <span className="font-medium text-ink-700">Комментарий службы:</span> {card.operator_note}
          </div>
        )}
        {((card.verified_ok_count ?? 0) > 0 || (card.reopened_count ?? 0) > 0) && (
          <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-500">
            {(card.verified_ok_count ?? 0) > 0 && (
              <span className="text-signal-600">
                👍 Подтверждено студентами: {card.verified_ok_count}
              </span>
            )}
            {(card.reopened_count ?? 0) > 0 && (
              <span className="text-signal-alert">
                🔄 Переоткрыто студентами: {card.reopened_count}
              </span>
            )}
          </div>
        )}
        {card.photo_urls && card.photo_urls.length > 0 && (
          <div className="mt-3">
            <div className="mb-1.5 text-[11px] font-medium text-ink-400">
              Фотографии с места ({card.photo_urls.length})
            </div>
            <div className="flex flex-wrap gap-2">
              {card.photo_urls.map((url) => (
                <a
                  key={url}
                  href={url}
                  target="_blank"
                  rel="noreferrer"
                  className="block h-20 w-28 overflow-hidden rounded-lg border border-paper-200 bg-paper-50 transition hover:border-ink-900"
                >
                  <img
                    src={url}
                    alt="Фото поломки"
                    className="h-full w-full object-cover"
                    loading="lazy"
                  />
                </a>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 2 колонки с тонким разделителем: Следующий шаг | Гипотеза ИИ */}
      <div className="grid divide-y divide-paper-200 border-b border-paper-200 sm:grid-cols-2 sm:divide-x sm:divide-y-0">
        <div className="min-w-0 p-5">
          <div className="text-xs font-medium text-ink-400">Следующий шаг</div>
          <div className="mt-1 break-words text-sm font-semibold text-ink-950">{card.next_step}</div>
          {(() => {
            const { intro, steps } = parseActionSteps(card.recommended_action);
            if (steps.length >= 2) {
              return (
                <div className="mt-2.5 space-y-2">
                  {intro && (
                    <p className="break-words text-xs leading-relaxed text-ink-600">{intro}</p>
                  )}
                  <ol className="space-y-2">
                    {steps.map((step, idx) => (
                      <li key={idx} className="flex items-start gap-2.5 text-xs leading-relaxed text-ink-600">
                        <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-paper-100 font-mono text-[10px] font-semibold text-ink-700 ring-1 ring-paper-200">
                          {idx + 1}
                        </span>
                        <span className="min-w-0 break-words">{step}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              );
            }
            return (
              <p className="mt-1.5 whitespace-pre-line break-words text-xs leading-relaxed text-ink-500">
                {card.recommended_action}
              </p>
            );
          })()}
          {(deptObj?.related_units || deptSourceUrls.length > 0) && (
            <div className="mt-3 space-y-1 border-t border-paper-200 pt-2.5 text-[11px] text-ink-500">
              {deptObj?.related_units && (
                <div className="break-words">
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
                      className="inline-flex max-w-full items-center gap-1 break-words font-mono text-[11px] font-medium text-signal-600 hover:underline"
                    >
                      {idx === 0
                        ? `Профиль подразделения на chesu.ru (${deptObj?.department_id})`
                        : 'Структура ЧГУ'}
                      <ExternalLink className="h-3 w-3 shrink-0" />
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="min-w-0 bg-paper-50/70 p-5">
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

      {/* Архитектурная схема конвергенции сигналов */}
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
            <div key={a.id} className="py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 font-mono text-[11px] text-ink-400">
                <span className="font-semibold text-ink-900">{a.id}</span>
                <span>{a.date}</span>
                {a.author_role && ROLE_LABELS[a.author_role] && (
                  <span className="font-sans text-ink-600">{ROLE_LABELS[a.author_role]}</span>
                )}
                {a.channel && CHANNEL_LABELS[a.channel] && (
                  <span
                    className={
                      a.channel === 'telegram' || a.channel === 'miniapp' || a.channel === 'web'
                        ? 'text-signal-600'
                        : 'text-ink-400'
                    }
                  >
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
          ))}
        </div>
      </div>
    </article>
  );
};

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUpRight,
  Bell,
  CheckCircle2,
  Loader2,
  MessageSquare,
  Mic,
  Camera,
  Send,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  Wrench,
} from 'lucide-react';
import { api } from '../api';
import type { CommunityChatMessage, IncidentCard } from '../types';

const NICK_KEY = 'unipulse_public_nick_v1';

function formatClock(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

interface Props {
  incidents: IncidentCard[];
  onJumpToIncident: (incidentId: string) => void;
  onIncidentVerified: (updated: IncidentCard, ok: boolean) => void;
}

export const NotificationsTab: React.FC<Props> = ({
  incidents,
  onJumpToIncident,
  onIncidentVerified,
}) => {
  const [messages, setMessages] = useState<CommunityChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [nick, setNick] = useState<string>(() => {
    try {
      return window.localStorage.getItem(NICK_KEY) || 'Студент';
    } catch {
      return 'Студент';
    }
  });
  const [text, setText] = useState('');
  const [attachedIncId, setAttachedIncId] = useState('');
  const [chatError, setChatError] = useState<string | null>(null);
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [verifiedLocal, setVerifiedLocal] = useState<Record<string, 'ok' | 'reopen'>>({});
  const listRef = useRef<HTMLDivElement | null>(null);
  const prevLenRef = useRef(0);

  const inProgressList = useMemo(
    () => incidents.filter((c) => c.status === 'in_progress'),
    [incidents],
  );
  const resolvedList = useMemo(
    () => incidents.filter((c) => c.status === 'resolved'),
    [incidents],
  );
  const criticalOpen = useMemo(
    () =>
      incidents.filter(
        (c) =>
          (c.severity === 'critical' || c.scope !== 'local') &&
          c.status !== 'resolved' &&
          c.status !== 'rejected',
      ),
    [incidents],
  );

  const loadChat = async (silent = false) => {
    try {
      const resp = await api.getCommunityChat(100);
      setMessages(resp.messages);
      setChatError(null);
    } catch (err) {
      if (!silent) {
        setChatError(err instanceof Error ? err.message : 'Не удалось загрузить чат');
      }
    } finally {
      if (!silent) setChatLoading(false);
    }
  };

  useEffect(() => {
    loadChat(false);
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') loadChat(true);
    }, 3000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (messages.length > prevLenRef.current) {
      listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' });
    }
    prevLenRef.current = messages.length;
  }, [messages.length]);

  const handleNickChange = (val: string) => {
    setNick(val);
    try {
      window.localStorage.setItem(NICK_KEY, val);
    } catch {
      // ignore
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = text.trim();
    if (!clean || sending) return;
    setSending(true);
    setChatError(null);
    try {
      const created = await api.postCommunityChat(
        nick.trim() || 'Студент',
        clean,
        attachedIncId || null,
      );
      setMessages((prev) => (prev.some((m) => m.id === created.id) ? prev : [...prev, created]));
      setText('');
      setAttachedIncId('');
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Ошибка отправки');
    } finally {
      setSending(false);
    }
  };

  const handleVerify = async (card: IncidentCard, ok: boolean) => {
    setVerifyingId(card.incident_id);
    try {
      const updated = await api.verifyIncident(card.incident_id, ok, nick.trim() || 'Студент');
      setVerifiedLocal((prev) => ({ ...prev, [card.incident_id]: ok ? 'ok' : 'reopen' }));
      onIncidentVerified(updated, ok);
    } finally {
      setVerifyingId(null);
    }
  };

  return (
    <section className="grid items-start gap-5 lg:grid-cols-12">
      {/* Левая колонка: Живые уведомления служб и полезная информация */}
      <div className="min-w-0 space-y-4 lg:col-span-7">
        {/* Сводка */}
        <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-200 px-5 py-4">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-signal-600" />
              <div>
                <h1 className="font-display text-lg font-bold text-ink-950">
                  Уведомления и статусы работ
                </h1>
                <p className="text-xs text-ink-500">
                  Актуальная информация от служб ЧГУ: что сейчас чинят и что уже исправлено
                </p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-3 divide-x divide-paper-200">
            <div className="bg-paper-50/70 p-3.5 sm:p-4">
              <div className="font-display text-xl font-bold tabular-nums text-signal-warn sm:text-2xl">
                {inProgressList.length}
              </div>
              <div className="mt-0.5 text-xs text-ink-600">Решаются сейчас</div>
            </div>
            <div className="p-3.5 sm:p-4">
              <div className="font-display text-xl font-bold tabular-nums text-signal-600 sm:text-2xl">
                {resolvedList.length}
              </div>
              <div className="mt-0.5 text-xs text-ink-500">Решены</div>
            </div>
            <div className="p-3.5 sm:p-4">
              <div className="font-display text-xl font-bold tabular-nums text-ink-950 sm:text-2xl">
                {criticalOpen.length}
              </div>
              <div className="mt-0.5 text-xs text-ink-500">На контроле</div>
            </div>
          </div>
        </div>

        {/* Блок 1: Что сейчас решается */}
        <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="flex items-center justify-between border-b border-paper-200 px-5 py-3">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-950">
              <Wrench className="h-3.5 w-3.5 text-signal-warn" />
              Проблемы в работе ({inProgressList.length})
            </span>
            <span className="font-mono text-[11px] text-ink-400">live</span>
          </div>

          {inProgressList.length === 0 ? (
            <div className="px-5 py-6 text-xs text-ink-500">
              Сейчас нет активных ремонтных уведомлений. Как только служба возьмёт проблему в работу, здесь сразу появится ориентир восстановления.
            </div>
          ) : (
            <div className="divide-y divide-paper-100">
              {inProgressList.map((card) => {
                const loc = [
                  card.building,
                  card.room ? (/^\d/.test(card.room) ? `ауд. ${card.room}` : card.room) : null,
                ]
                  .filter(Boolean)
                  .join(', ');
                const notice =
                  card.public_status_message ||
                  `Знаем про «${card.title}» — «${card.department}» уже на месте и устраняет проблему${
                    card.resolution_eta ? `, ориентир восстановления — ${card.resolution_eta}` : ''
                  }.`;
                return (
                  <div key={card.incident_id} className="space-y-1.5 px-5 py-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="h-2 w-2 rounded-full bg-signal-warn" />
                        <span className="font-mono font-semibold text-ink-900">
                          {card.incident_id}
                        </span>
                        <span className="font-semibold text-signal-warn">
                          Решается{card.resolution_eta ? ` · до ${card.resolution_eta}` : ''}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => onJumpToIncident(card.incident_id)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-ink-600 hover:text-ink-950"
                      >
                        Подробнее
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="text-sm font-semibold text-ink-950">{card.title}</div>
                    <p className="break-words text-xs leading-relaxed text-ink-600">{notice}</p>
                    <div className="text-[11px] text-ink-400">
                      {card.department}
                      {loc ? ` · ${loc}` : ''}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Блок 2: Недавно решённые + проверка студентами 👍/👎 */}
        <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="flex items-center justify-between border-b border-paper-200 px-5 py-3">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-950">
              <CheckCircle2 className="h-3.5 w-3.5 text-signal-600" />
              Недавно решённые ({resolvedList.length})
            </span>
            <span className="text-[11px] text-ink-400">проверка пользователями</span>
          </div>

          {resolvedList.length === 0 ? (
            <div className="px-5 py-5 text-xs text-ink-500">
              Решённых за текущую смену проблем пока нет.
            </div>
          ) : (
            <div className="divide-y divide-paper-100">
              {resolvedList.map((card) => {
                const voted = verifiedLocal[card.incident_id];
                const isBusy = verifyingId === card.incident_id;
                return (
                  <div key={card.incident_id} className="space-y-2 px-5 py-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="h-2 w-2 rounded-full bg-signal-500" />
                        <span className="font-mono font-semibold text-ink-900">
                          {card.incident_id}
                        </span>
                        <span className="font-medium text-signal-600">Решена</span>
                        {(card.verified_ok_count ?? 0) > 0 && (
                          <span className="font-mono text-[11px] text-ink-400">
                            · 👍 {card.verified_ok_count}
                          </span>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => onJumpToIncident(card.incident_id)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-ink-600 hover:text-ink-950"
                      >
                        Досье
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="text-sm font-semibold text-ink-950">{card.title}</div>
                    <div className="text-xs text-ink-500">
                      Устранено подразделением «{card.department}». Всё действительно работает?
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      {voted ? (
                        <span className="text-xs font-medium text-signal-600">
                          {voted === 'ok'
                            ? '👍 Спасибо! Подтверждение учтено.'
                            : '🔄 Проблема возвращена службе на доработку.'}
                        </span>
                      ) : (
                        <>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleVerify(card, true)}
                            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1 text-xs font-medium text-ink-900 transition hover:border-signal-500 disabled:opacity-50"
                          >
                            <ThumbsUp className="h-3.5 w-3.5 text-signal-600" />
                            Да, починили
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleVerify(card, false)}
                            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-3 py-1 text-xs font-medium text-ink-700 transition hover:border-signal-alert hover:text-signal-alert disabled:opacity-50"
                          >
                            <ThumbsDown className="h-3.5 w-3.5" />
                            Всё ещё не работает
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Блок 3: Памятка для пользователей */}
        <div className="rounded-xl border border-paper-200 bg-white p-5">
          <h2 className="font-display text-sm font-bold text-ink-950">
            Как работает система уведомлений ЧГУ
          </h2>
          <ul className="mt-2.5 space-y-2 text-xs leading-relaxed text-ink-600">
            <li className="flex items-start gap-2">
              <Mic className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-600" />
              <span>
                В Telegram-боте <strong>@MegaMozgQ_bot</strong> можно отправлять жалобы текстом,{' '}
                <strong>голосовым сообщением</strong> или сразу с <strong>фото поломки</strong>.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <Camera className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-600" />
              <span>
                Как только дежурная служба нажмёт «Решается» с ориентиром времени, бот сам пришлёт
                уведомление всем, кто сообщал об этой проблеме.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-600" />
              <span>
                Личные данные (телефоны, почта, ФИО) автоматически скрываются Щитом ПДн (152-ФЗ).
              </span>
            </li>
          </ul>
        </div>
      </div>

      {/* Правая колонка: Общий чат пользователей (ТОЛЬКО на сайте) */}
      <div className="min-w-0 lg:sticky lg:top-20 lg:col-span-5">
        <div className="overflow-hidden rounded-xl border border-paper-200 bg-white">
          <div className="flex items-center justify-between gap-2 border-b border-paper-200 px-4 py-3.5">
            <div className="flex min-w-0 items-center gap-2">
              <MessageSquare className="h-4 w-4 shrink-0 text-signal-600" />
              <div className="min-w-0">
                <h2 className="font-display text-sm font-bold text-ink-950">
                  Чат пользователей
                </h2>
                <p className="truncate text-[11px] text-ink-500">
                  Обсуждение обстановки в корпусах · только на сайте
                </p>
              </div>
            </div>
            <span className="shrink-0 font-mono text-[10px] text-ink-400">
              ПДн скрываются
            </span>
          </div>

          <div
            ref={listRef}
            className="min-h-[300px] max-h-[52vh] space-y-2.5 overflow-y-auto bg-paper-50/50 p-4"
          >
            {chatLoading ? (
              <div className="flex items-center justify-center gap-2 py-12 text-xs text-ink-500">
                <Loader2 className="h-4 w-4 animate-spin text-signal-500" />
                Загружаем чат...
              </div>
            ) : messages.length === 0 ? (
              <div className="rounded-lg border border-paper-200 bg-white p-5 text-center text-xs leading-relaxed text-ink-500">
                Сообщений пока нет. Напишите, как обстановка в вашем корпусе или аудитории!
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className="rounded-xl border border-paper-200 bg-white px-3.5 py-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2 font-mono text-[10px] text-ink-400">
                    <span className="font-sans font-semibold text-ink-900">{m.author_name}</span>
                    <span>{formatClock(m.created_at)}</span>
                  </div>
                  {m.incident_id && (
                    <button
                      type="button"
                      onClick={() => onJumpToIncident(m.incident_id!)}
                      className="mt-1 inline-block rounded border border-paper-200 bg-paper-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-800 hover:border-ink-900"
                    >
                      {m.incident_id} →
                    </button>
                  )}
                  <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed text-ink-800">
                    {m.text}
                  </p>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleSend} className="space-y-2 border-t border-paper-200 bg-white p-3.5">
            {chatError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-900">
                {chatError}
              </div>
            )}

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="text"
                value={nick}
                onChange={(e) => handleNickChange(e.target.value)}
                maxLength={40}
                placeholder="Ваше имя (напр. Студент)"
                className="min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs text-ink-900 focus:border-ink-900 focus:bg-white focus:outline-none"
              />
              <select
                value={attachedIncId}
                onChange={(e) => setAttachedIncId(e.target.value)}
                className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs text-ink-700 focus:border-ink-900 focus:bg-white focus:outline-none"
              >
                <option value="">Без привязки к сбою</option>
                {incidents.slice(0, 15).map((inc) => (
                  <option key={inc.incident_id} value={inc.incident_id}>
                    [{inc.incident_id}] {inc.title}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex min-w-0 items-center gap-2">
              <input
                type="text"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Написать в общий чат..."
                className="min-w-0 flex-1 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-sm text-ink-950 focus:border-ink-900 focus:bg-white focus:outline-none"
              />
              <button
                type="submit"
                disabled={sending || !text.trim()}
                className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 rounded-lg bg-ink-950 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-45"
              >
                {sending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-300" />
                ) : (
                  <Send className="h-3.5 w-3.5 text-teal-300" />
                )}
              </button>
            </div>
          </form>
        </div>
      </div>
    </section>
  );
};

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Loader2, MessageSquare, Send, Users } from 'lucide-react';
import { api } from '../api';
import type { AdminChatMessage, AdminChatRoom, AdminId, IncidentCard } from '../types';

const SOURCE_LABELS: Record<string, string> = {
  web: 'сайт',
  admin_miniapp: 'Mini App',
  admin_bot: 'Telegram',
};

function formatClock(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

interface Props {
  adminId: AdminId;
  source: 'web' | 'admin_miniapp';
  incidents: IncidentCard[];
  onJumpToIncident?: (incidentId: string) => void;
  onMessagesLoaded?: (messages: AdminChatMessage[]) => void;
}

export const AdminChatPanel: React.FC<Props> = ({
  adminId,
  source,
  incidents,
  onJumpToIncident,
  onMessagesLoaded,
}) => {
  const partnerId: AdminId = adminId === '111' ? '222' : '111';
  const [room, setRoom] = useState<AdminChatRoom>('general');
  const [messages, setMessages] = useState<AdminChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [text, setText] = useState('');
  const [attachedIncId, setAttachedIncId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const prevVisibleLenRef = useRef(0);

  const loadChat = async (silent = false) => {
    try {
      const resp = await api.getAdminChat(150, 'all');
      setMessages(resp.messages);
      onMessagesLoaded?.(resp.messages);
      setError(null);
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Не удалось загрузить чат');
      }
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    loadChat(false);
    const id = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        loadChat(true);
      }
    }, 2500);
    return () => window.clearInterval(id);
  }, []);

  const roomCounts = useMemo(() => {
    let general = 0;
    let dm = 0;
    for (const m of messages) {
      if (m.room === 'general') general += 1;
      else dm += 1;
    }
    return { general, dm };
  }, [messages]);

  const visibleMessages = useMemo(
    () => messages.filter((m) => (m.room || 'dm') === room),
    [messages, room],
  );

  useEffect(() => {
    if (visibleMessages.length !== prevVisibleLenRef.current) {
      listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' });
    }
    prevVisibleLenRef.current = visibleMessages.length;
  }, [visibleMessages.length, room]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = text.trim();
    if (!clean || sending) return;
    setSending(true);
    setError(null);
    try {
      const created = await api.postAdminChat(
        adminId,
        clean,
        source,
        attachedIncId || null,
        room,
      );
      setMessages((prev) => {
        const next = prev.some((m) => m.id === created.id) ? prev : [...prev, created];
        onMessagesLoaded?.(next);
        return next;
      });
      setText('');
      setAttachedIncId('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка отправки');
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="min-w-0 overflow-hidden rounded-xl border border-paper-200 bg-white">
      {/* Шапка с переключателем: Общий чат | Личный (111 <-> 222) */}
      <div className="space-y-2.5 border-b border-paper-200 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex flex-wrap rounded-lg border border-paper-200 bg-paper-50 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setRoom('general')}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 font-semibold transition ${
                room === 'general'
                  ? 'bg-ink-950 text-white'
                  : 'text-ink-600 hover:text-ink-950'
              }`}
            >
              <Users className="h-3.5 w-3.5" />
              Общий чат
              <span
                className={`font-mono text-[10px] ${
                  room === 'general' ? 'text-teal-300' : 'text-ink-400'
                }`}
              >
                {roomCounts.general}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setRoom('dm')}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 font-semibold transition ${
                room === 'dm'
                  ? 'bg-ink-950 text-white'
                  : 'text-ink-600 hover:text-ink-950'
              }`}
            >
              <MessageSquare className="h-3.5 w-3.5" />
              Личный ({adminId} ↔ {partnerId})
              <span
                className={`font-mono text-[10px] ${
                  room === 'dm' ? 'text-teal-300' : 'text-ink-400'
                }`}
              >
                {roomCounts.dm}
              </span>
            </button>
          </div>

          <span className="font-mono text-[10px] text-ink-400">
            сайт · Mini App · Telegram
          </span>
        </div>

        <p className="text-[11px] text-ink-500">
          {room === 'general' ? (
            <>
              Общий канал всех служб и кабинетов · Вы:{' '}
              <span className="font-semibold text-ink-900">Кабинет {adminId}</span>
            </>
          ) : (
            <>
              Личная переписка · Вы:{' '}
              <span className="font-semibold text-ink-900">Кабинет {adminId}</span> →{' '}
              <span className="font-semibold text-ink-900">Кабинет {partnerId}</span>
            </>
          )}
        </p>
      </div>

      {/* Лента сообщений */}
      <div
        ref={listRef}
        className="min-h-[280px] max-h-[52vh] space-y-2.5 overflow-y-auto bg-paper-50/50 p-4 sm:p-5"
      >
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-xs text-ink-500">
            <Loader2 className="h-4 w-4 animate-spin text-signal-500" />
            Загружаем сообщения...
          </div>
        ) : visibleMessages.length === 0 ? (
          <div className="rounded-lg border border-paper-200 bg-white p-6 text-center text-xs leading-relaxed text-ink-500">
            {room === 'general' ? (
              <>
                В <strong>Общем чате служб</strong> пока пусто. Напишите объявление или сводку по смене — её увидят все кабинеты на сайте, в Админ Mini App и в @UniPulseAdm_Bot.
              </>
            ) : (
              <>
                В личном чате с <strong>Кабинетом {partnerId}</strong> пока нет сообщений. Напишите — оно сразу появится на сайте, в Mini App и в Telegram.
              </>
            )}
          </div>
        ) : (
          visibleMessages.map((m) => {
            const isMine = m.sender === adminId;
            return (
              <div
                key={m.id}
                className={`flex flex-col ${isMine ? 'items-end' : 'items-start'}`}
              >
                <div className="mb-1 flex items-center gap-1.5 font-mono text-[10px] text-ink-400">
                  <span className="font-semibold text-ink-700">Кабинет {m.sender}</span>
                  <span>· {formatClock(m.created_at)}</span>
                  <span>· {SOURCE_LABELS[m.source] || m.source}</span>
                </div>
                <div
                  className={`max-w-[88%] break-words rounded-xl px-3.5 py-2.5 text-xs leading-relaxed sm:max-w-[75%] sm:text-sm ${
                    isMine
                      ? 'bg-ink-900 text-white'
                      : 'border border-paper-200 bg-white text-ink-900'
                  }`}
                >
                  {m.incident_id && (
                    <div className="mb-1.5">
                      {onJumpToIncident ? (
                        <button
                          type="button"
                          onClick={() => onJumpToIncident(m.incident_id!)}
                          className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold transition ${
                            isMine
                              ? 'bg-white/15 text-teal-300 hover:bg-white/25'
                              : 'border border-paper-200 bg-paper-50 text-ink-900 hover:border-ink-900'
                          }`}
                        >
                          {m.incident_id} →
                        </button>
                      ) : (
                        <span
                          className={`inline-block rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                            isMine ? 'bg-white/15 text-teal-300' : 'bg-paper-100 text-ink-900'
                          }`}
                        >
                          {m.incident_id}
                        </span>
                      )}
                    </div>
                  )}
                  <p className="whitespace-pre-wrap break-words">{m.text}</p>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Поле отправки */}
      <form onSubmit={handleSend} className="space-y-2 border-t border-paper-200 bg-white p-3 sm:p-4">
        {error && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-900">
            {error}
          </div>
        )}

        {incidents.length > 0 && (
          <select
            value={attachedIncId}
            onChange={(e) => setAttachedIncId(e.target.value)}
            className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1.5 text-xs text-ink-700 focus:border-ink-900 focus:bg-white focus:outline-none"
          >
            <option value="">Без привязки к проблеме (опционально)</option>
            {incidents.slice(0, 20).map((inc) => (
              <option key={inc.incident_id} value={inc.incident_id}>
                [{inc.incident_id}] {inc.title}
              </option>
            ))}
          </select>
        )}

        <div className="flex min-w-0 items-center gap-2">
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              room === 'general'
                ? 'Написать в Общий чат служб...'
                : `Личное сообщение в Кабинет ${partnerId}...`
            }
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
            <span className="hidden sm:inline">Отправить</span>
          </button>
        </div>
      </form>
    </div>
  );
};

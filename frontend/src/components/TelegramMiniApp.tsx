import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bot,
  Check,
  ChevronDown,
  ChevronUp,
  Loader2,
  MapPin,
  PlusCircle,
  RotateCcw,
  Send,
  ShieldCheck,
  ThumbsUp,
} from 'lucide-react';
import { api } from '../api';
import type {
  AnalysisResult,
  AnalystChatMessage,
  CreatedAppealItem,
  IncidentCard,
} from '../types';

type MiniTab = 'chat' | 'report' | 'pulse';
type MiniSort = 'newest' | 'count' | 'priority';

interface TgWebAppApi {
  ready?: () => void;
  expand?: () => void;
  initData?: string;
  initDataUnsafe?: {
    user?: { first_name?: string; username?: string };
  };
  HapticFeedback?: {
    impactOccurred?: (style: 'light' | 'medium' | 'heavy') => void;
    notificationOccurred?: (type: 'success' | 'warning' | 'error') => void;
  };
}

function getTgWebApp(): TgWebAppApi | undefined {
  return (window as unknown as { Telegram?: { WebApp?: TgWebAppApi } }).Telegram?.WebApp;
}

interface ChatBubble {
  role: 'user' | 'assistant';
  content: string;
  intent?: 'chat' | 'incident_report' | 'clarify' | 'attach_photo';
  incident?: IncidentCard | null;
  createdItems?: CreatedAppealItem[];
  statusNotice?: string;
  appealId?: string | null;
  piiCount?: number;
  cited?: string[];
}

const BUILDINGS = [
  'Учебный корпус, б-р Дудаева, 17',
  'Учебный корпус №1, ул. А. Шерипова, 32',
  'Учебный корпус №2, ул. А. Шерипова, 32',
  'Общежитие, ул. Льва Яшина, 31',
  'Библиотека, ул. А. Шерипова, 32',
  'Столовая, б-р Дудаева, 17',
  'Пищеблок, ул. Субры Кишиевой (Киевская), 33',
];

const QUICK_CATEGORIES = [
  { label: 'Интернет / UComplex', prefix: 'Не работает интернет или UComplex: ' },
  { label: 'Отопление / Окна', prefix: 'Холодно в аудитории / не греют радиаторы или сломано окно: ' },
  { label: 'Свет / Розетки', prefix: 'Не горят лампы или сломана розетка: ' },
  { label: 'Проектор / ПК', prefix: 'Не работает проектор или компьютер: ' },
  { label: 'Справки / Расписание', prefix: 'Вопрос по справкам или расписанию: ' },
  { label: 'Столовая / Общежитие', prefix: 'Проблема в столовой или общежитии: ' },
];

const CHAT_SUGGESTIONS = [
  'Что и где сейчас не так?',
  'Какие проблемы на б-р Дудаева, 17?',
  'В 3-21 на Дудаева не открывается UComplex',
];

function renderBold(text: string): React.ReactNode {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
      <strong key={i} className="font-semibold">
        {part.slice(2, -2)}
      </strong>
    ) : (
      part
    ),
  );
}

const MINI_CHAT_KEY = 'unipulse_miniapp_chat_v1';
const MINI_DRAFT_KEY = 'unipulse_miniapp_draft_v1';
const MINI_CONFIRMED_KEY = 'unipulse_miniapp_confirmed_v1';

function buildMiniWelcome(userName: string): ChatBubble {
  return {
    role: 'assistant',
    content: `${userName ? `Привет, ${userName}! ` : 'Привет! '}Я ИИ-поддержка UniPulse ЧГУ. Спросите, что и где сейчас не так, или опишите проблему — я скрою ПДн и сразу передам её в службу.`,
  };
}

function loadMiniChat(userName: string): ChatBubble[] {
  try {
    const raw = window.localStorage.getItem(MINI_CHAT_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (
        Array.isArray(parsed) &&
        parsed.length > 0 &&
        parsed.every(
          (m) =>
            m &&
            typeof m === 'object' &&
            (m.role === 'user' || m.role === 'assistant') &&
            typeof m.content === 'string',
        )
      ) {
        return parsed;
      }
    }
  } catch {
    // ignore storage read error
  }
  return [buildMiniWelcome(userName)];
}

export const TelegramMiniApp: React.FC = () => {
  const tg = getTgWebApp();
  const userName = tg?.initDataUnsafe?.user?.first_name || '';

  const [tab, setTab] = useState<MiniTab>('chat');
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [sortBy, setSortBy] = useState<MiniSort>('newest');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [confirmedIds, setConfirmedIds] = useState<Set<string>>(() => {
    try {
      const raw = window.localStorage.getItem(MINI_CONFIRMED_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) return new Set(parsed.map(String));
      }
    } catch {
      // ignore
    }
    return new Set();
  });
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Чат ИИ-поддержки
  const [messages, setMessages] = useState<ChatBubble[]>(() => loadMiniChat(userName));
  const [chatInput, setChatInput] = useState<string>(() => {
    try {
      return window.localStorage.getItem(MINI_DRAFT_KEY) || '';
    } catch {
      return '';
    }
  });
  const [chatSending, setChatSending] = useState(false);
  const chatListRef = useRef<HTMLDivElement | null>(null);

  // Экран быстрой подачи сбоя
  const [repBuilding, setRepBuilding] = useState('');
  const [repRoom, setRepRoom] = useState('');
  const [repText, setRepText] = useState('');
  const [repSending, setRepSending] = useState(false);
  const [repDone, setRepDone] = useState<{
    appealId: string;
    department: string;
    piiCount: number;
    masked: string;
    incident: IncidentCard | null;
    statusNotice: string;
    items: CreatedAppealItem[];
  } | null>(null);

  const haptic = (style: 'light' | 'medium' = 'light') => {
    tg?.HapticFeedback?.impactOccurred?.(style);
  };

  const notify = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3500);
  };

  const loadData = async () => {
    try {
      const res = await api.getAnalysis();
      setData(res);
    } catch {
      // ignore transient poll error
    }
  };

  const lastVerRef = useRef<string | null>(null);

  useEffect(() => {
    tg?.ready?.();
    tg?.expand?.();
    loadData();
    const timer = window.setInterval(async () => {
      if (document.visibilityState !== 'visible') return;
      try {
        const pv = await api.getPulseVersion();
        if (lastVerRef.current === null) {
          lastVerRef.current = pv.version;
          return;
        }
        if (pv.version !== lastVerRef.current) {
          lastVerRef.current = pv.version;
          await loadData();
        }
      } catch {
        // ignore
      }
    }, 4000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    try {
      window.localStorage.setItem(MINI_CHAT_KEY, JSON.stringify(messages.slice(-40)));
    } catch {
      // ignore
    }
    if (chatListRef.current) {
      chatListRef.current.scrollTop = chatListRef.current.scrollHeight;
    }
  }, [messages, chatSending]);

  useEffect(() => {
    try {
      window.localStorage.setItem(MINI_DRAFT_KEY, chatInput);
    } catch {
      // ignore
    }
  }, [chatInput]);

  useEffect(() => {
    try {
      window.localStorage.setItem(MINI_CONFIRMED_KEY, JSON.stringify(Array.from(confirmedIds)));
    } catch {
      // ignore
    }
  }, [confirmedIds]);

  const clearMiniChat = () => {
    if (chatSending) return;
    haptic('light');
    try {
      window.localStorage.removeItem(MINI_CHAT_KEY);
    } catch {
      // ignore
    }
    setMessages([buildMiniWelcome(userName)]);
  };

  const sortedIncidents = useMemo(() => {
    if (!data) return [];
    const list = data.incidents.filter((c) => c.status !== 'resolved');
    if (sortBy === 'newest') {
      list.sort((a, b) => {
        const la = a.is_live_updated ? 1 : 0;
        const lb = b.is_live_updated ? 1 : 0;
        if (la !== lb) return lb - la;
        const ta = a.updated_at || a.date_last;
        const tb = b.updated_at || b.date_last;
        if (ta !== tb) return tb.localeCompare(ta);
        return b.priority_score - a.priority_score;
      });
    } else if (sortBy === 'count') {
      list.sort((a, b) => b.appeals_count - a.appeals_count || b.priority_score - a.priority_score);
    } else {
      list.sort((a, b) => b.priority_score - a.priority_score || b.appeals_count - a.appeals_count);
    }
    return list;
  }, [data, sortBy]);

  const sendChat = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || chatSending) return;
    haptic('light');

    const history: AnalystChatMessage[] = messages
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, { role: 'user', content: trimmed }]);
    setChatInput('');
    setChatSending(true);
    try {
      const resp = await api.botSupport(trimmed, history, 'miniapp', userName);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: resp.reply,
          intent: resp.intent,
          incident: resp.matched_incident,
          createdItems: resp.created_items,
          statusNotice: resp.status_notice,
          appealId: resp.created_appeal_id,
          piiCount: resp.pii_redacted_count,
          cited: resp.cited_incident_ids,
        },
      ]);
      if (resp.intent === 'incident_report') {
        tg?.HapticFeedback?.notificationOccurred?.('success');
        await loadData();
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Не удалось связаться с ИИ: ${err instanceof Error ? err.message : 'ошибка сети'}`,
        },
      ]);
    } finally {
      setChatSending(false);
    }
  };

  const handleReportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (repText.trim().length < 4 || repSending) return;
    haptic('medium');
    setRepSending(true);
    try {
      const out = await api.submitLiveAppeal(
        repText.trim(),
        repBuilding.trim(),
        repRoom.trim(),
        'miniapp',
      );
      setRepDone({
        appealId: out.appeal.id,
        department: out.appeal.department,
        piiCount: out.appeal.pii_count,
        masked: out.appeal.text_masked,
        incident: out.matched_incident,
        statusNotice: out.status_notice || '',
        items: out.items || [],
      });
      setRepText('');
      setRepRoom('');
      tg?.HapticFeedback?.notificationOccurred?.('success');
      notify('Сообщение отправлено и поднято вверх ленты');
      await loadData();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Ошибка отправки');
    } finally {
      setRepSending(false);
    }
  };

  const handleMeToo = async (inc: IncidentCard) => {
    if (confirmedIds.has(inc.incident_id) || confirmingId) return;
    haptic('medium');
    setConfirmingId(inc.incident_id);
    try {
      const updated = await api.confirmMeToo(inc.incident_id);
      setConfirmedIds((prev) => new Set(prev).add(inc.incident_id));
      setData((prev) =>
        prev
          ? {
              ...prev,
              summary: { ...prev.summary, total_appeals: prev.summary.total_appeals + 1 },
              incidents: prev.incidents.map((c) => (c.incident_id === updated.incident_id ? updated : c)),
            }
          : prev,
      );
      tg?.HapticFeedback?.notificationOccurred?.('success');
      notify(`Подтверждено (+1) · ${inc.incident_id}`);
      await loadData();
    } catch {
      notify('Не удалось отправить подтверждение');
    } finally {
      setConfirmingId(null);
    }
  };

  const jumpToCard = (incidentId: string) => {
    haptic('light');
    setExpandedId(incidentId);
    setTab('pulse');
  };

  return (
    <div className="mx-auto flex h-[100dvh] max-w-md flex-col overflow-x-hidden bg-paper-50 text-ink-900">
      {/* Компактная нативная шапка приложения */}
      <header className="flex h-13 shrink-0 items-center justify-between border-b border-paper-200 bg-white px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <svg viewBox="0 0 28 28" className="h-7 w-7 shrink-0" aria-hidden="true">
            <rect width="28" height="28" rx="7" fill="#071A20" />
            <polyline
              points="4,15 9,15 11.5,8 15,20 18,12 20,15 24,15"
              fill="none"
              stroke="#4FD1C5"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <div className="leading-tight">
            <div className="font-display text-sm font-bold text-ink-950">UniPulse</div>
            <div className="text-[11px] text-ink-400">
              {userName ? `ЧГУ · ${userName}` : 'Поддержка ЧГУ им. А.А. Кадырова'}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          {tab === 'chat' && messages.length > 1 && !chatSending && (
            <button
              type="button"
              onClick={clearMiniChat}
              aria-label="Очистить чат"
              title="Очистить чат"
              className="flex h-7 w-7 items-center justify-center rounded-full border border-paper-200 bg-paper-50 text-ink-500 transition hover:border-ink-900 hover:text-ink-950"
            >
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
          )}
          <div className="inline-flex items-center gap-1.5 rounded-full border border-paper-200 bg-paper-50 px-2.5 py-1 font-mono text-[10px] text-ink-600">
            <span className="h-1.5 w-1.5 rounded-full bg-signal-500" />
            {data ? `${data.summary.total_incidents} очаг.` : 'онлайн'}
          </div>
        </div>
      </header>

      {toast && (
        <div className="fixed left-1/2 top-15 z-50 w-[88%] max-w-sm -translate-x-1/2 rounded-lg bg-ink-950 px-3.5 py-2 text-center text-xs font-medium text-white shadow-lg">
          {toast}
        </div>
      )}

      {/* === ЭКРАН 1: ИИ-ПОДДЕРЖКА (ЧАТ) === */}
      {tab === 'chat' && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div ref={chatListRef} className="flex-1 space-y-3 overflow-y-auto px-3.5 py-3.5">
            {messages.map((m, idx) => (
              <div
                key={idx}
                className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-[13.5px] leading-relaxed ${
                    m.role === 'user'
                      ? 'rounded-br-sm bg-ink-950 text-white'
                      : 'rounded-bl-sm border border-paper-200 bg-white text-ink-900'
                  }`}
                >
                  <div className="whitespace-pre-wrap">{renderBold(m.content)}</div>

                  {m.intent === 'incident_report' && m.createdItems && m.createdItems.length >= 2 ? (
                    <div className="mt-2.5 space-y-2 rounded-xl border border-signal-500/30 bg-signal-50 p-2.5 text-xs text-ink-900">
                      <div className="font-semibold text-ink-950">
                        Разделено на {m.createdItems.length} отдельные заявки:
                      </div>
                      {m.createdItems.map((it, i) => (
                        <div key={it.appeal_id} className="rounded-lg bg-white p-2 ring-1 ring-paper-200">
                          <div className="font-semibold text-ink-950">
                            {i + 1}. {it.department}
                          </div>
                          {it.incident_id && (
                            <div className="mt-0.5 font-medium text-signal-600">
                              [{it.incident_id}] {it.incident_title} ({it.appeals_count})
                            </div>
                          )}
                          {it.incident_id && (
                            <button
                              type="button"
                              onClick={() => jumpToCard(it.incident_id!)}
                              className="mt-1.5 rounded-md bg-paper-50 px-2 py-0.5 text-[11px] font-semibold text-ink-950 ring-1 ring-paper-200"
                            >
                              Смотреть {it.incident_id} →
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : m.intent === 'incident_report' && m.incident ? (
                    <div className="mt-2.5 rounded-xl border border-signal-500/30 bg-signal-50 p-2.5 text-xs text-ink-900">
                      <div className="flex items-center justify-between gap-2 font-semibold">
                        <span>Зафиксировано ({m.appealId})</span>
                        {!!m.piiCount && (
                          <span className="inline-flex items-center gap-1 font-mono text-[10px] text-signal-600">
                            <ShieldCheck className="h-3 w-3" />
                            ПДн: {m.piiCount}
                          </span>
                        )}
                      </div>
                      <div className="mt-1 font-medium text-signal-600">
                        [{m.incident.incident_id}] {m.incident.title} ({m.incident.appeals_count})
                      </div>
                      {m.incident.evidence?.causal_link_ru && (
                        <div className="mt-1 text-[11px] text-ink-600">
                          {m.incident.evidence.causal_link_ru}
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={() => jumpToCard(m.incident!.incident_id)}
                        className="mt-2 rounded-lg bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-950 shadow-sm ring-1 ring-paper-200"
                      >
                        Смотреть в Пульсе →
                      </button>
                    </div>
                  ) : null}

                  {m.intent !== 'incident_report' && m.cited && m.cited.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-paper-100 pt-2">
                      {m.cited.map((cid) => (
                        <button
                          key={cid}
                          type="button"
                          onClick={() => jumpToCard(cid)}
                          className="rounded-md border border-paper-200 bg-paper-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-ink-800"
                        >
                          {cid} →
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {chatSending && (
              <div className="flex items-center gap-2 px-1 text-xs text-ink-500">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-signal-500" />
                ИИ-поддержка печатает...
              </div>
            )}
          </div>

          {/* Быстрые подсказки над строкой ввода */}
          <div className="flex gap-1.5 overflow-x-auto border-t border-paper-200 bg-white/80 px-3 py-2">
            {CHAT_SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                disabled={chatSending}
                onClick={() => sendChat(s)}
                className="shrink-0 rounded-full border border-paper-200 bg-paper-50 px-3 py-1 text-[11px] font-medium text-ink-800 active:bg-ink-900 active:text-white"
              >
                {s}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendChat(chatInput);
            }}
            className="flex items-center gap-2 border-t border-paper-200 bg-white px-3 py-2.5"
          >
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Спросите ИИ или опишите сбой..."
              className="min-w-0 flex-1 rounded-xl border border-paper-200 bg-paper-50 px-3.5 py-2.5 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              disabled={chatSending || !chatInput.trim()}
              aria-label="Отправить"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-signal-500 text-white transition active:scale-95 disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      )}

      {/* === ЭКРАН 2: БЫСТРАЯ ПОДАЧА СБОЯ === */}
      {tab === 'report' && (
        <div className="flex-1 overflow-y-auto px-3.5 py-4">
          <div className="rounded-2xl border border-paper-200 bg-white p-4">
            <h1 className="font-display text-base font-bold text-ink-950">Сообщить о проблеме</h1>
            <p className="mt-0.5 text-xs text-ink-500">
              Заявка сразу попадёт наверх живой ленты и свяжется с причиной сбоя
            </p>

            <form onSubmit={handleReportSubmit} className="mt-4 space-y-3.5">
              <div>
                <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-400">
                  1. Выберите корпус
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {BUILDINGS.map((b) => {
                    const active = repBuilding === b;
                    return (
                      <button
                        key={b}
                        type="button"
                        onClick={() => {
                          haptic('light');
                          setRepBuilding(active ? '' : b);
                        }}
                        className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                          active
                            ? 'border-ink-950 bg-ink-950 text-white'
                            : 'border-paper-200 bg-paper-50 text-ink-800'
                        }`}
                      >
                        {b}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-400">
                  2. Аудитория / место (необязательно)
                </div>
                <input
                  type="text"
                  value={repRoom}
                  onChange={(e) => setRepRoom(e.target.value)}
                  placeholder="Например: 305, холл, столовая..."
                  className="w-full rounded-xl border border-paper-200 bg-paper-50 px-3.5 py-2.5 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
                />
              </div>

              <div>
                <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-400">
                  3. Что случилось?
                </div>
                <div className="mb-2 flex flex-wrap gap-1.5">
                  {QUICK_CATEGORIES.map((c) => (
                    <button
                      key={c.label}
                      type="button"
                      onClick={() => {
                        haptic('light');
                        setRepText((prev) => (prev.trim() ? prev : c.prefix));
                      }}
                      className="rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1 text-[11px] text-ink-700"
                    >
                      {c.label}
                    </button>
                  ))}
                </div>
                <textarea
                  rows={4}
                  required
                  value={repText}
                  onChange={(e) => setRepText(e.target.value)}
                  placeholder="Опишите проблему своими словами..."
                  className="w-full rounded-xl border border-paper-200 bg-paper-50 p-3 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
                />
              </div>

              <div className="flex items-center gap-2 rounded-xl bg-paper-50 px-3 py-2 text-[11px] text-ink-500">
                <ShieldCheck className="h-4 w-4 shrink-0 text-signal-500" />
                <span>Щит ПДн автоматически скроет телефон и ФИО до сохранения</span>
              </div>

              <button
                type="submit"
                disabled={repSending || repText.trim().length < 4}
                className="flex min-h-[46px] w-full items-center justify-center gap-2 rounded-xl bg-signal-500 px-4 text-sm font-semibold text-white transition active:scale-[0.99] disabled:opacity-40"
              >
                {repSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                Отправить сообщение о сбое
              </button>
            </form>

            {repDone && (
              <div className="mt-4 space-y-2 rounded-xl border border-signal-500/30 bg-signal-50 p-3.5 text-xs">
                {repDone.items.length >= 2 ? (
                  <>
                    <div className="font-semibold text-ink-950">
                      🧠 ИИ выделил {repDone.items.length} разные проблемы и направил каждую в свою службу:
                    </div>
                    {repDone.items.map((it, i) => (
                      <div key={it.appeal_id} className="rounded-lg bg-white p-2.5 ring-1 ring-paper-200">
                        <div className="font-semibold text-ink-950">
                          {i + 1}. ({it.appeal_id}) → {it.department}
                        </div>
                        <div className="mt-0.5 text-ink-700">{it.text_masked}</div>
                        {it.incident_id && (
                          <button
                            type="button"
                            onClick={() => jumpToCard(it.incident_id!)}
                            className="mt-1.5 rounded-lg bg-ink-950 px-2.5 py-1 text-[11px] font-semibold text-white"
                          >
                            Открыть [{it.incident_id}]
                          </button>
                        )}
                      </div>
                    ))}
                  </>
                ) : (
                  <>
                    <div className="font-semibold text-ink-950">
                      ✅ Принято ({repDone.appealId}) → {repDone.department}
                    </div>
                    {repDone.piiCount > 0 && (
                      <div className="text-signal-600">
                        🛡️ Скрыто ПДн: {repDone.piiCount} — {repDone.masked}
                      </div>
                    )}
                    {repDone.statusNotice && (
                      <div className="rounded-lg border border-paper-200 bg-white px-2.5 py-2 font-medium text-ink-950">
                        {repDone.statusNotice}
                      </div>
                    )}
                    {repDone.incident && (
                      <div className="pt-1">
                        <div className="font-medium text-ink-900">
                          Карточка [{repDone.incident.incident_id}]: {repDone.incident.title} ({repDone.incident.appeals_count} обращ.)
                        </div>
                        {repDone.incident.evidence?.causal_link_ru && (
                          <div className="mt-1 text-[11px] text-ink-600">
                            {repDone.incident.evidence.causal_link_ru}
                          </div>
                        )}
                        <button
                          type="button"
                          onClick={() => jumpToCard(repDone.incident!.incident_id)}
                          className="mt-2 rounded-lg bg-ink-950 px-3 py-1.5 text-[11px] font-semibold text-white"
                        >
                          Открыть в Пульсе
                        </button>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* === ЭКРАН 3: ЖИВОЙ ПУЛЬС + «У МЕНЯ ТОЖЕ (+1)» === */}
      {tab === 'pulse' && (
        <div className="flex-1 space-y-3 overflow-y-auto px-3.5 py-3.5">
          {data && (
            <div className="rounded-2xl bg-[#071A20] p-4 text-white">
              <div className="flex items-center justify-between text-[11px] text-teal-200/80">
                <span className="font-mono uppercase tracking-wider">Пульс кампуса · Live</span>
                <span className="font-mono">ПДн скрыто: {data.summary.pii_total_redacted}</span>
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2">
                <div>
                  <div className="font-mono text-xl font-bold">{data.summary.total_appeals}</div>
                  <div className="text-[11px] text-slate-300">Обращений</div>
                </div>
                <div>
                  <div className="font-mono text-xl font-bold text-teal-300">
                    {data.summary.total_incidents}
                  </div>
                  <div className="text-[11px] text-slate-300">Очагов</div>
                </div>
                <div>
                  <div className="font-mono text-xl font-bold">{data.summary.systemic_incidents}</div>
                  <div className="text-[11px] text-slate-300">Системных</div>
                </div>
              </div>
            </div>
          )}

          {/* Сортировка: Новые / Массовые / Срочные */}
          <div className="grid grid-cols-3 gap-1 rounded-xl border border-paper-200 bg-white p-1">
            {(
              [
                ['newest', 'Новые'],
                ['count', 'По кол-ву'],
                ['priority', 'Срочные'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  haptic('light');
                  setSortBy(id);
                }}
                className={`rounded-lg py-1.5 text-xs font-semibold transition ${
                  sortBy === id ? 'bg-ink-950 text-white' : 'text-ink-500'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="space-y-2.5 pb-2">
            {sortedIncidents.map((inc) => {
              const isOpen = expandedId === inc.incident_id;
              const isConfirmed = confirmedIds.has(inc.incident_id);
              const loc = [
                inc.building,
                inc.room &&
                !(inc.building && !/^\d/.test(inc.room) && inc.building.toLowerCase().includes(inc.room.toLowerCase()))
                  ? /^\d/.test(inc.room)
                    ? `ауд. ${inc.room}`
                    : inc.room
                  : null,
              ]
                .filter(Boolean)
                .join(' · ');

              return (
                <article
                  key={inc.incident_id}
                  className="rounded-2xl border border-paper-200 bg-white p-3.5"
                >
                  <button
                    type="button"
                    onClick={() => setExpandedId(isOpen ? null : inc.incident_id)}
                    className="w-full text-left"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-[11px] font-semibold text-ink-400">
                          {inc.incident_id}
                        </span>
                        {inc.is_live_updated && (
                          <span className="rounded bg-signal-500/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-signal-600">
                            LIVE
                          </span>
                        )}
                        {inc.status === 'in_progress' && (
                          <span className="rounded bg-ink-900 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-teal-300">
                            Решается{inc.resolution_eta ? ` · ${inc.resolution_eta}` : ''}
                          </span>
                        )}
                        {inc.status === 'resolved' && (
                          <span className="rounded bg-signal-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-signal-600">
                            Решена
                          </span>
                        )}
                        <span className="rounded bg-paper-100 px-1.5 py-0.5 text-[10px] font-medium text-ink-600">
                          {inc.department}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono text-sm font-bold text-ink-950">
                        {inc.appeals_count}
                      </span>
                    </div>

                    <h3 className="mt-1.5 text-sm font-semibold leading-snug text-ink-950">
                      {inc.title}
                    </h3>

                    <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-ink-400">
                      <span className="inline-flex min-w-0 items-center gap-1">
                        <MapPin className="h-3 w-3 shrink-0" />
                        <span className="truncate">{loc || 'Весь университет'}</span>
                      </span>
                      <span className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap font-mono">
                        {inc.date_last}
                        {isOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                      </span>
                    </div>
                  </button>

                  {isOpen && (
                    <div className="mt-3 space-y-2 border-t border-paper-100 pt-2.5 text-xs text-ink-700">
                      <p className="leading-relaxed">{inc.summary}</p>
                      {inc.evidence?.causal_link_ru && (
                        <div className="rounded-lg bg-signal-50 px-2.5 py-2 text-[11px] text-ink-800">
                          {inc.evidence.causal_link_ru}
                        </div>
                      )}
                      <div className="text-[11px] text-ink-500">
                        <strong className="text-ink-700">Рекомендация:</strong>
                        {(() => {
                          const normalized = (inc.recommended_action || '')
                            .trim()
                            .replace(/\r\n/g, '\n')
                            .replace(/(^|\s)(\d{1,2})\)\s+/g, '\n$2) ')
                            .replace(/(^|[.!?]\s+)(\d{1,2})\.\s+(?=[А-ЯЁA-Z])/g, '$1\n$2. ');
                          const lines = normalized
                            .split('\n')
                            .map((s) => s.trim())
                            .filter(Boolean);
                          const itemRe = /^(?:\d{1,2}[).]|[-•–])\s+/;
                          const firstIdx = lines.findIndex((l) => itemRe.test(l));
                          const numberedCount = lines.filter((l) => itemRe.test(l)).length;
                          if (numberedCount >= 2) {
                            const intro = firstIdx > 0 ? lines.slice(0, firstIdx).join(' ') : null;
                            const steps = lines
                              .slice(Math.max(0, firstIdx))
                              .map((s) => s.replace(itemRe, '').trim())
                              .filter(Boolean);
                            return (
                              <div className="mt-1.5 space-y-1.5">
                                {intro && <p className="leading-relaxed">{intro}</p>}
                                <ol className="space-y-1.5">
                                  {steps.map((step, i) => (
                                    <li key={i} className="flex items-start gap-1.5 leading-relaxed">
                                      <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-paper-100 font-mono text-[9px] font-semibold text-ink-700 ring-1 ring-paper-200">
                                        {i + 1}
                                      </span>
                                      <span className="min-w-0 break-words">{step}</span>
                                    </li>
                                  ))}
                                </ol>
                              </div>
                            );
                          }
                          if (lines.length >= 2) {
                            return (
                              <ol className="mt-1.5 space-y-1.5">
                                {lines.map((step, i) => (
                                  <li key={i} className="flex items-start gap-1.5 leading-relaxed">
                                    <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-paper-100 font-mono text-[9px] font-semibold text-ink-700 ring-1 ring-paper-200">
                                      {i + 1}
                                    </span>
                                    <span className="min-w-0 break-words">{step}</span>
                                  </li>
                                ))}
                              </ol>
                            );
                          }
                          return <span> {inc.recommended_action}</span>;
                        })()}
                      </div>
                      {(inc.status === 'in_progress' || inc.status === 'resolved') && (
                        <div className="rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-2 text-[11px] leading-relaxed text-ink-800">
                          <div className="font-semibold text-ink-950">
                            {inc.status === 'in_progress'
                              ? `Проблема решается${inc.resolution_eta ? ` (ориентир — ${inc.resolution_eta})` : ''}`
                              : 'Проблема решена'}
                          </div>
                          {inc.public_status_message && <div className="mt-0.5">{inc.public_status_message}</div>}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="mt-3 flex items-center justify-between border-t border-paper-100 pt-2.5">
                    <span className="text-[11px] text-ink-400">Тоже столкнулись с этим?</span>
                    <button
                      type="button"
                      disabled={isConfirmed || confirmingId === inc.incident_id}
                      onClick={() => handleMeToo(inc)}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition active:scale-95 ${
                        isConfirmed
                          ? 'bg-signal-50 text-signal-600'
                          : 'border border-paper-200 bg-paper-50 text-ink-900 hover:border-ink-950'
                      }`}
                    >
                      {confirmingId === inc.incident_id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : isConfirmed ? (
                        <Check className="h-3.5 w-3.5" />
                      ) : (
                        <ThumbsUp className="h-3.5 w-3.5" />
                      )}
                      {isConfirmed ? 'Подтверждено' : 'У меня тоже (+1)'}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      )}

      {/* Нативная 3-вкладочная нижняя панель Mini App */}
      <nav className="grid shrink-0 grid-cols-3 border-t border-paper-200 bg-white px-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-1.5">
        <MiniNavBtn
          active={tab === 'chat'}
          onClick={() => {
            haptic('light');
            setTab('chat');
          }}
          icon={<Bot className="h-5 w-5" />}
          label="ИИ-Чат"
        />
        <MiniNavBtn
          active={tab === 'report'}
          onClick={() => {
            haptic('light');
            setTab('report');
          }}
          icon={<PlusCircle className="h-5 w-5" />}
          label="Сообщить"
        />
        <MiniNavBtn
          active={tab === 'pulse'}
          onClick={() => {
            haptic('light');
            setTab('pulse');
          }}
          icon={<Activity className="h-5 w-5" />}
          label="Пульс"
        />
      </nav>
    </div>
  );
};

const MiniNavBtn: React.FC<{
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}> = ({ active, onClick, icon, label }) => (
  <button
    type="button"
    onClick={onClick}
    className={`flex min-h-[48px] flex-col items-center justify-center gap-0.5 text-[11px] font-medium transition ${
      active ? 'text-signal-600' : 'text-ink-400'
    }`}
  >
    {icon}
    <span>{label}</span>
  </button>
);

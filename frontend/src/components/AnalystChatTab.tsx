import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Loader2, RotateCcw, Send } from 'lucide-react';
import { api } from '../api';
import type { AnalystChatMessage } from '../types';

interface Props {
  datasetName: string;
  onJumpToIncident: (incidentId: string) => void;
}

interface ChatItem extends AnalystChatMessage {
  cited?: string[];
  provider?: string;
  latencyMs?: number;
}

const CHAT_STORAGE_KEY = 'unipulse_analyst_chat_v1';
const DRAFT_STORAGE_KEY = 'unipulse_analyst_draft_v1';

function buildWelcomeMessage(datasetName: string): ChatItem {
  return {
    role: 'assistant',
    content: `ИИ-аналитик UniPulse подключён к набору «${datasetName}». Все персональные данные предварительно скрыты. Задайте вопрос — отвечу по фактам со ссылками на ID проблем.`,
  };
}

function loadSavedMessages(datasetName: string): ChatItem[] {
  try {
    const raw = window.localStorage.getItem(CHAT_STORAGE_KEY);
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
  return [buildWelcomeMessage(datasetName)];
}

function renderRichText(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
      <strong key={idx} className="font-semibold">
        {part.slice(2, -2)}
      </strong>
    ) : (
      part
    ),
  );
}

const STARTER_PROMPTS = [
  'Что и где сейчас не так в университете?',
  'Какие проблемы в учебном корпусе на б-р Дудаева, 17?',
  'Подготовь короткую сводку для ректора на 3 пункта',
  'Какая нагрузка на подразделения ЧГУ и какие системные сбои найдены?',
];

export const AnalystChatTab: React.FC<Props> = ({ datasetName, onJumpToIncident }) => {
  const [messages, setMessages] = useState<ChatItem[]>(() => loadSavedMessages(datasetName));
  const [input, setInput] = useState<string>(() => {
    try {
      return window.localStorage.getItem(DRAFT_STORAGE_KEY) || '';
    } catch {
      return '';
    }
  });
  const [loading, setLoading] = useState(false);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setMessages((prev) =>
      prev.length === 1 && prev[0].role === 'assistant'
        ? [buildWelcomeMessage(datasetName)]
        : prev,
    );
  }, [datasetName]);

  useEffect(() => {
    try {
      window.localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(messages.slice(-40)));
    } catch {
      // ignore storage write error
    }
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, loading]);

  useEffect(() => {
    try {
      window.localStorage.setItem(DRAFT_STORAGE_KEY, input);
    } catch {
      // ignore storage write error
    }
  }, [input]);

  const clearChat = () => {
    if (loading) return;
    try {
      window.localStorage.removeItem(CHAT_STORAGE_KEY);
    } catch {
      // ignore
    }
    setMessages([buildWelcomeMessage(datasetName)]);
  };

  const sendQuestion = async (q: string) => {
    const trimmed = q.trim();
    if (trimmed.length < 2 || loading) return;

    const history: AnalystChatMessage[] = messages
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, { role: 'user', content: trimmed }]);
    setInput('');
    setLoading(true);
    try {
      const resp = await api.askAnalyst(trimmed, history);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: resp.answer,
          cited: resp.cited_incident_ids,
          provider: resp.provider_used,
          latencyMs: resp.latency_ms,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `Ошибка запроса: ${err instanceof Error ? err.message : 'сервер недоступен'}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="mx-auto max-w-4xl rounded-xl border border-paper-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-200 px-5 py-4">
        <div>
          <h2 className="font-display text-lg font-bold text-ink-950">ИИ-Аналитик ЧГУ</h2>
          <p className="mt-0.5 text-xs text-ink-500">
            Ответы строго по загруженным обращениям с проверяемыми ссылками на карточки проблем
          </p>
        </div>
        {messages.length > 1 && !loading && (
          <button
            type="button"
            onClick={clearChat}
            className="inline-flex items-center gap-1.5 rounded-lg border border-paper-200 bg-white px-2.5 py-1.5 text-xs font-medium text-ink-700 transition hover:border-ink-900 hover:text-ink-950"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Очистить чат
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-1.5 border-b border-paper-200 bg-paper-50 px-5 py-3">
        {STARTER_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={loading}
            onClick={() => sendQuestion(prompt)}
            className="rounded-lg border border-paper-200 bg-white px-3 py-1.5 text-left text-xs text-ink-800 transition hover:border-ink-900 disabled:opacity-50"
          >
            {prompt}
          </button>
        ))}
      </div>

      <div ref={listRef} className="max-h-[480px] min-h-[280px] space-y-4 overflow-y-auto px-5 py-5">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}
          >
            <div
              className={`max-w-[86%] min-w-0 break-words rounded-xl px-4 py-3 text-sm leading-relaxed ${
                m.role === 'user'
                  ? 'bg-ink-900 text-white'
                  : 'border border-paper-200 bg-paper-50 text-ink-900'
              }`}
            >
              <div className="whitespace-pre-wrap">{renderRichText(m.content)}</div>

              {m.cited && m.cited.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5 border-t border-paper-200 pt-2.5">
                  {m.cited.map((cid) => (
                    <button
                      key={cid}
                      type="button"
                      onClick={() => onJumpToIncident(cid)}
                      className="inline-flex items-center gap-1 rounded-md border border-paper-200 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-ink-900 transition hover:border-signal-500 hover:text-signal-600"
                    >
                      {cid}
                      <ArrowUpRight className="h-3 w-3" />
                    </button>
                  ))}
                </div>
              )}

              {m.provider && (
                <div className="mt-2 font-mono text-[10px] text-ink-400">
                  {m.provider}
                  {m.latencyMs ? ` · ${(m.latencyMs / 1000).toFixed(1)} с` : ''}
                </div>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex items-center gap-2 text-xs text-ink-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-signal-500" />
            Анализирую сводку проблем...
          </div>
        )}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion(input);
        }}
        className="flex items-center gap-2 border-t border-paper-200 p-3.5"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Спросите про любой корпус, аудиторию или службу..."
          className="min-w-0 flex-1 rounded-lg border border-paper-200 bg-paper-50 px-3.5 py-2.5 text-sm focus:border-ink-900 focus:bg-white focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading || input.trim().length < 2}
          className="inline-flex min-h-[42px] items-center gap-1.5 rounded-lg bg-ink-900 px-4 py-2 text-xs font-semibold text-white transition hover:bg-ink-800 disabled:opacity-40"
        >
          <Send className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Отправить</span>
        </button>
      </form>
    </section>
  );
};

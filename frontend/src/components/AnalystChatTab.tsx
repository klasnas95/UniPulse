import React, { useState } from 'react';
import { Bot, Loader2, Send, Sparkles, User } from 'lucide-react';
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
  'Что самое срочное в университете прямо сейчас?',
  'Какие проблемы чаще всего возникают во 2 корпусе?',
  'Подготовь короткую сводку для ректора на 3 пункта',
  'Сколько персональных данных скрыл Щит ПДн?',
];

export const AnalystChatTab: React.FC<Props> = ({ datasetName, onJumpToIncident }) => {
  const [messages, setMessages] = useState<ChatItem[]>([
    {
      role: 'assistant',
      content: `Я ИИ-аналитик UniPulse. Я вижу все карточки и обращения из набора «${datasetName}» (персональные данные скрыты). Задайте вопрос — отвечу строго по фактам со ссылками на ID проблем.`,
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);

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
          content: `Не удалось получить ответ: ${err instanceof Error ? err.message : 'ошибка сервера'}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="flex flex-col rounded-2xl border border-slate-200/90 bg-white shadow-sm">
      {/* Заголовок */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 p-4">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-petrol-900 text-mint-200">
            <Sparkles className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-petrol-950">
              ИИ-Аналитик ЧГУ
            </h2>
            <p className="text-xs text-slate-500">
              Вопросы к загруженным обращениям с проверкой фактов и ссылками на карточки проблем
            </p>
          </div>
        </div>
      </div>

      {/* Быстрые вопросы */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-100 bg-mint-50/50 px-4 py-2.5">
        {STARTER_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            disabled={loading}
            onClick={() => sendQuestion(prompt)}
            className="rounded-lg border border-mint-200 bg-white px-2.5 py-1 text-left text-xs font-medium text-petrol-900 transition hover:border-mint-500 hover:bg-mint-50 disabled:opacity-50"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* Лента сообщений */}
      <div className="max-h-[460px] min-h-[260px] space-y-3 overflow-y-auto p-4">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex items-start gap-2.5 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}
          >
            <span
              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${
                m.role === 'user'
                  ? 'bg-mint-600 text-white'
                  : 'bg-petrol-900 text-mint-200'
              }`}
            >
              {m.role === 'user' ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
            </span>

            <div
              className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                m.role === 'user'
                  ? 'bg-petrol-900 text-white'
                  : 'bg-slate-50 text-petrol-950 ring-1 ring-slate-200/80'
              }`}
            >
              <div className="whitespace-pre-wrap">{renderRichText(m.content)}</div>

              {m.cited && m.cited.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5 border-t border-slate-200/70 pt-2">
                  {m.cited.map((cid) => (
                    <button
                      key={cid}
                      type="button"
                      onClick={() => onJumpToIncident(cid)}
                      className="rounded-md bg-mint-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-petrol-900 hover:bg-mint-200"
                    >
                      Открыть {cid}
                    </button>
                  ))}
                </div>
              )}

              {m.provider && (
                <div className="mt-1.5 font-mono text-[10px] text-slate-500">
                  {m.provider} {m.latencyMs ? `· ${m.latencyMs} мс` : ''}
                </div>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-mint-600" />
            ИИ-Аналитик изучает карточки проблем...
          </div>
        )}
      </div>

      {/* Поле ввода */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendQuestion(input);
        }}
        className="flex items-center gap-2 border-t border-slate-100 p-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Спросите про корпуса, службы, ауд. 305 или сводку для ректора..."
          className="min-w-0 flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-mint-500 focus:outline-none focus:ring-2 focus:ring-mint-500/20"
        />
        <button
          type="submit"
          disabled={loading || input.trim().length < 2}
          className="inline-flex min-h-[42px] items-center gap-1.5 rounded-xl bg-petrol-900 px-4 py-2 text-xs font-semibold text-white transition hover:bg-petrol-800 disabled:opacity-45"
        >
          <Send className="h-4 w-4" />
          <span className="hidden sm:inline">Спросить</span>
        </button>
      </form>
    </section>
  );
};

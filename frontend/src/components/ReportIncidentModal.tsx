import React, { useEffect, useState } from 'react';
import { ArrowUpRight, Loader2, Send, ShieldCheck, X } from 'lucide-react';
import { api } from '../api';
import type { CreatedAppealItem } from '../types';

interface Props {
  open: boolean;
  onClose: () => void;
  onSubmitted: (incidentId: string | null) => Promise<void>;
  onJumpToIncident: (incidentId: string) => void;
}

const QUICK_EXAMPLES = [
  {
    label: '2 проблемы сразу: Wi-Fi в 3-21 + столовая',
    text: 'В аудитории 3-21 на Дудаева пропал интернет и Wi-Fi, а ещё в столовой на Дудаева сломался терминал и огромная очередь',
  },
  {
    label: 'UComplex не открывается в 3-21 (+ПДн)',
    text: 'На паре в 3-21 учебного корпуса на Дудаева не открывается UComplex и онлайн-тест! Мой тел +7 928 555-01-42, Иванов Алексей Петрович',
  },
  {
    label: 'Холодные радиаторы в 3-21',
    text: 'В 3-21 на бульваре Дудаева 17 совсем не греют батареи, сидим в куртках',
  },
];

export const ReportIncidentModal: React.FC<Props> = ({
  open,
  onClose,
  onSubmitted,
  onJumpToIncident,
}) => {
  const [text, setText] = useState('');
  const [building, setBuilding] = useState('');
  const [room, setRoom] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    appealId: string;
    department: string;
    piiCount: number;
    maskedText: string;
    incidentId: string | null;
    incidentTitle: string | null;
    incidentCount: number;
    causalLink: string;
    statusNotice: string;
    splitCount: number;
    items: CreatedAppealItem[];
  } | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (text.trim().length < 4 || sending) return;
    setSending(true);
    setError(null);
    try {
      const out = await api.submitLiveAppeal(text.trim(), building.trim(), room.trim());
      const inc = out.matched_incident;
      const items = out.items || [];
      setResult({
        appealId: out.appeal.id,
        department: out.appeal.department,
        piiCount: items.length > 1 ? items.reduce((s, x) => s + (x.pii_count || 0), 0) : out.appeal.pii_count,
        maskedText: out.appeal.text_masked,
        incidentId: inc ? inc.incident_id : null,
        incidentTitle: inc ? inc.title : null,
        incidentCount: inc ? inc.appeals_count : 1,
        causalLink: inc?.evidence?.causal_link_ru || '',
        statusNotice: out.status_notice || '',
        splitCount: out.split_count || items.length || 1,
        items,
      });
      setText('');
      setBuilding('');
      setRoom('');
      await onSubmitted(inc ? inc.incident_id : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось отправить сообщение');
    } finally {
      setSending(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-ink-950/50 p-0 backdrop-blur-[1px] sm:items-center sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Сообщить о сбое"
        className="w-full max-w-lg rounded-t-2xl border border-paper-200 bg-white p-5 shadow-xl sm:rounded-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="font-display text-base font-bold text-ink-950">Сообщить о сбое</h2>
            <p className="mt-0.5 text-xs text-ink-500">
              Щит ПДн автоматически скроет ФИО и телефон, а ИИ определит службу и свяжет сигнал с причиной
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрыть"
            className="rounded-lg p-1.5 text-ink-400 transition hover:bg-paper-100 hover:text-ink-900"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {QUICK_EXAMPLES.map((ex) => (
            <button
              key={ex.label}
              type="button"
              onClick={() => {
                setText(ex.text);
                setResult(null);
              }}
              className="rounded-md border border-paper-200 bg-paper-50 px-2.5 py-1 text-[11px] text-ink-700 transition hover:border-ink-900 hover:text-ink-950"
            >
              {ex.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="mt-3 space-y-2.5">
          <textarea
            rows={4}
            required
            autoFocus
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Опишите проблему (например: «В 3-21 на Дудаева не открывается UComplex» или «В 210 нет света»)..."
            className="w-full rounded-lg border border-paper-200 bg-paper-50 p-3 text-sm text-ink-950 placeholder:text-ink-400 focus:border-ink-900 focus:bg-white focus:outline-none"
          />

          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={building}
              onChange={(e) => setBuilding(e.target.value)}
              placeholder="Корпус (необязательно)"
              className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-ink-900 placeholder:text-ink-400 focus:border-ink-900 focus:bg-white focus:outline-none"
            />
            <input
              type="text"
              value={room}
              onChange={(e) => setRoom(e.target.value)}
              placeholder="Аудитория (необязательно)"
              className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs text-ink-900 placeholder:text-ink-400 focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="min-h-[40px] rounded-lg border border-paper-200 bg-white px-3.5 py-2 text-xs font-medium text-ink-700 transition hover:border-ink-900"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={sending || text.trim().length < 4}
              className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-signal-500 px-4 py-2 text-xs font-semibold text-white transition hover:bg-signal-600 disabled:opacity-40"
            >
              {sending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
              Отправить сообщение
            </button>
          </div>
        </form>

        {result && (
          <div className="mt-4 space-y-2 rounded-lg border border-signal-500/30 bg-signal-50 p-3.5 text-xs text-ink-900">
            {result.splitCount >= 2 && result.items.length >= 2 ? (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink-950">
                    ИИ увидел {result.items.length} разные проблемы и направил каждую в свою службу:
                  </span>
                  {result.piiCount > 0 && (
                    <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] text-signal-600">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      ПДн: {result.piiCount}
                    </span>
                  )}
                </div>
                <div className="space-y-2">
                  {result.items.map((it, i) => (
                    <div
                      key={it.appeal_id}
                      className="rounded-lg border border-paper-200 bg-white p-2.5"
                    >
                      <div className="font-semibold text-ink-950">
                        {i + 1}. ({it.appeal_id}) → {it.department}
                      </div>
                      <p className="mt-0.5 text-ink-700">{it.text_masked}</p>
                      {it.status_notice && (
                        <p className="mt-1 font-medium text-signal-warn">{it.status_notice}</p>
                      )}
                      {it.incident_id && (
                        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-signal-600">
                            [{it.incident_id}] {it.incident_title} ({it.appeals_count} обращ.)
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onJumpToIncident(it.incident_id!);
                            }}
                            className="inline-flex items-center gap-1 rounded-md border border-paper-200 bg-paper-50 px-2 py-0.5 text-[11px] font-semibold text-ink-900 transition hover:border-ink-900"
                          >
                            Открыть {it.incident_id}
                            <ArrowUpRight className="h-3 w-3" />
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">
                    Принято ({result.appealId}) → {result.department}
                  </span>
                  {result.piiCount > 0 && (
                    <span className="inline-flex items-center gap-1 font-mono text-[11px] text-signal-600">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      ПДн скрыто: {result.piiCount}
                    </span>
                  )}
                </div>
                <p className="text-ink-700">{result.maskedText}</p>
                {result.statusNotice && (
                  <div className="rounded-md border border-paper-200 bg-white px-2.5 py-2 text-xs font-medium text-ink-950">
                    {result.statusNotice}
                  </div>
                )}
                {result.incidentId ? (
                  <div className="pt-1">
                    <div className="font-medium text-signal-600">
                      Связано с [{result.incidentId}] {result.incidentTitle} ({result.incidentCount} обращ.)
                    </div>
                    {result.causalLink && (
                      <p className="mt-0.5 text-[11px] text-ink-600">{result.causalLink}</p>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        onJumpToIncident(result.incidentId!);
                      }}
                      className="mt-2 inline-flex items-center gap-1 rounded-md border border-paper-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-900 transition hover:border-ink-900"
                    >
                      Открыть карточку {result.incidentId}
                      <ArrowUpRight className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <div className="font-medium text-ink-600">Записано как единичный сигнал на дашборде.</div>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

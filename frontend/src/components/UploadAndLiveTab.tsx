import React, { useState } from 'react';
import { FileSpreadsheet, Loader2, Send, Upload } from 'lucide-react';
import { api } from '../api';
import type { AnalysisResult, CreatedAppealItem } from '../types';

interface Props {
  onAnalysisReady: (res: AnalysisResult, message: string) => void;
  onLiveAdded: () => Promise<void>;
}

const QUICK_LIVE_SAMPLES = [
  {
    label: 'Сбой сети в ауд. 3-21 (+ПДн)',
    text: 'На паре в 3-21 корпуса на Дудаева снова не открывается UComplex и онлайн-тест! Мой номер +7 928 555-01-42, Иванов Алексей Петрович',
  },
  {
    label: 'Холодно в ауд. 3-21 (Дудаева)',
    text: 'В 3-21 учебного корпуса на бульваре Дудаева 17 совсем холодные радиаторы, сидим в куртках',
  },
  {
    label: 'Очередь в столовой на Дудаева',
    text: 'На большой перемене в столовой на б-р Дудаева 17 очередь до входа, не успеваем на пару',
  },
];

export const UploadAndLiveTab: React.FC<Props> = ({ onAnalysisReady, onLiveAdded }) => {
  const [appealsFile, setAppealsFile] = useState<File | null>(null);
  const [deptFile, setDeptFile] = useState<File | null>(null);
  const [useLlm, setUseLlm] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [liveText, setLiveText] = useState('');
  const [liveBuilding, setLiveBuilding] = useState('');
  const [liveRoom, setLiveRoom] = useState('');
  const [liveSending, setLiveSending] = useState(false);
  const [liveResult, setLiveResult] = useState<{
    appealId: string;
    department: string;
    piiCount: number;
    incidentTitle: string | null;
    incidentCount: number;
    maskedText: string;
    statusNotice: string;
    items: CreatedAppealItem[];
  } | null>(null);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!appealsFile) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.uploadCsv(appealsFile, deptFile, useLlm);
      onAnalysisReady(
        res,
        `Обработан файл ${res.dataset_name}: ${res.summary.total_appeals} обращ. → ${res.summary.total_incidents} групп за ${res.summary.processing_seconds} с`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось обработать CSV');
    } finally {
      setLoading(false);
    }
  };

  const handlePreset = async (
    preset: 'chgu_v2' | 'demo' | 'holdout' | 'holdout_cp1251',
    label: string,
  ) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzePreset(preset, useLlm);
      onAnalysisReady(
        res,
        `Загружен набор «${label}»: ${res.summary.total_appeals} обращений (${res.csv_meta.encoding || 'utf-8'})`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ошибка загрузки набора');
    } finally {
      setLoading(false);
    }
  };

  const handleLiveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (liveText.trim().length < 4) return;
    setLiveSending(true);
    setError(null);
    try {
      const out = await api.submitLiveAppeal(liveText.trim(), liveBuilding.trim(), liveRoom.trim());
      setLiveResult({
        appealId: out.appeal.id,
        department: out.appeal.department,
        piiCount: out.appeal.pii_count,
        incidentTitle: out.matched_incident
          ? `[${out.matched_incident.incident_id}] ${out.matched_incident.title}`
          : null,
        incidentCount: out.matched_incident ? out.matched_incident.appeals_count : 1,
        maskedText: out.appeal.text_masked,
        statusNotice: out.status_notice || '',
        items: out.items || [],
      });
      setLiveText('');
      await onLiveAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось отправить обращение');
    } finally {
      setLiveSending(false);
    }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="min-w-0 rounded-xl border border-paper-200 bg-white p-5">
        <h2 className="font-display text-base font-bold text-ink-950">Загрузить новый CSV-набор</h2>
        <p className="mt-0.5 text-xs text-ink-500">
          Автоопределение UTF-8 / Windows-1251, разделителей «,» / «;» и названий колонок
        </p>

        <form onSubmit={handleUpload} className="mt-4 space-y-3">
          <label className="block cursor-pointer rounded-lg border border-dashed border-ink-400/50 bg-paper-50 p-5 text-center transition hover:border-ink-900">
            <FileSpreadsheet className="mx-auto h-6 w-6 text-ink-700" />
            <div className="mt-2 text-sm font-semibold text-ink-900">
              {appealsFile ? appealsFile.name : 'Выбрать файл appeals.csv'}
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-ink-400">
              ID · Дата · Текст · Корпус · Аудитория
            </div>
            <input
              type="file"
              accept=".csv,.txt"
              className="hidden"
              onChange={(e) => setAppealsFile(e.target.files?.[0] || null)}
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-paper-200 bg-paper-50 px-3.5 py-2.5 text-xs">
            <span className="text-ink-700">
              {deptFile ? `Справочник: ${deptFile.name}` : 'Свой departments.csv (необязательно)'}
            </span>
            <span className="font-semibold text-signal-600">Выбрать</span>
            <input
              type="file"
              accept=".csv"
              className="hidden"
              onChange={(e) => setDeptFile(e.target.files?.[0] || null)}
            />
          </label>

          <label className="flex items-center gap-2.5 text-xs text-ink-700">
            <input
              type="checkbox"
              checked={useLlm}
              onChange={(e) => setUseLlm(e.target.checked)}
              className="h-4 w-4 rounded accent-signal-500"
            />
            <span>Сразу обогатить карточки через активную LLM (медленнее, но подробнее)</span>
          </label>

          <button
            type="submit"
            disabled={!appealsFile || loading}
            className="inline-flex min-h-[42px] w-full items-center justify-center gap-2 rounded-lg bg-ink-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-ink-800 disabled:opacity-40"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            Запустить анализ CSV
          </button>
        </form>

        <div className="mt-5 border-t border-paper-200 pt-4">
          <div className="text-xs font-medium text-ink-500">Готовые проверочные наборы:</div>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('chgu_v2', 'Официальный ЧГУ v2 (500)')}
              className="rounded-lg border border-signal-500/40 bg-signal-50/40 px-3 py-2 text-left text-xs transition hover:border-signal-600"
            >
              <div className="font-semibold text-ink-950">Официальный ЧГУ v2</div>
              <div className="font-mono text-[11px] text-signal-600">500 обр. · 14 отделов</div>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('demo', 'Демо ЧГУ (345)')}
              className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-left text-xs transition hover:border-ink-900"
            >
              <div className="font-semibold text-ink-900">Демо ЧГУ</div>
              <div className="font-mono text-[11px] text-ink-400">345 · UTF-8</div>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('holdout', 'Новый Holdout (150)')}
              className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-left text-xs transition hover:border-ink-900"
            >
              <div className="font-semibold text-ink-900">Holdout</div>
              <div className="font-mono text-[11px] text-ink-400">150 новых</div>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('holdout_cp1251', 'Excel cp1251')}
              className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-left text-xs transition hover:border-ink-900"
            >
              <div className="font-semibold text-ink-900">Excel тест</div>
              <div className="font-mono text-[11px] text-ink-400">cp1251 · «;»</div>
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
            {error}
          </div>
        )}
      </section>

      <section className="min-w-0 rounded-xl border border-paper-200 bg-white p-5">
        <h2 className="font-display text-base font-bold text-ink-950">Живая подача обращения</h2>
        <p className="mt-0.5 text-xs text-ink-500">
          Работает по тому же пайплайну, что и Telegram-бот @MegaMozgQ_bot: скрывает ПДн и сразу обновляет дашборд
        </p>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {QUICK_LIVE_SAMPLES.map((sample) => (
            <button
              key={sample.label}
              type="button"
              onClick={() => setLiveText(sample.text)}
              className="rounded-lg border border-paper-200 bg-paper-50 px-2.5 py-1 text-xs text-ink-800 transition hover:border-ink-900"
            >
              {sample.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleLiveSubmit} className="mt-3 space-y-2.5">
          <textarea
            rows={4}
            value={liveText}
            onChange={(e) => setLiveText(e.target.value)}
            placeholder="Опишите проблему в свободной форме (можно добавить вымышленный телефон или ФИО для проверки Щита ПДн)..."
            className="w-full rounded-lg border border-paper-200 bg-paper-50 p-3 text-sm text-ink-950 placeholder:text-ink-400 focus:border-ink-900 focus:bg-white focus:outline-none"
          />

          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={liveBuilding}
              onChange={(e) => setLiveBuilding(e.target.value)}
              placeholder="Корпус (необязательно)"
              className="w-full min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
            <input
              type="text"
              value={liveRoom}
              onChange={(e) => setLiveRoom(e.target.value)}
              placeholder="Аудитория (необязательно)"
              className="w-full min-w-0 rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={liveSending || liveText.trim().length < 4}
            className="inline-flex min-h-[42px] w-full items-center justify-center gap-2 rounded-lg bg-signal-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-signal-600 disabled:opacity-40"
          >
            {liveSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            Отправить обращение
          </button>
        </form>

        {liveResult && (
          <div className="mt-4 rounded-lg border border-signal-500/30 bg-signal-50 p-3.5 text-xs text-ink-900">
            {liveResult.items.length >= 2 ? (
              <div className="space-y-2">
                <div className="font-semibold text-ink-950">
                  ИИ выделил {liveResult.items.length} разные проблемы и направил в профильные службы:
                </div>
                {liveResult.items.map((it, idx) => (
                  <div key={it.appeal_id} className="rounded-md border border-paper-200 bg-white p-2.5">
                    <div className="font-semibold">
                      {idx + 1}. ({it.appeal_id}) → {it.department}
                    </div>
                    <div className="mt-0.5 text-ink-700">{it.text_masked}</div>
                    {it.incident_id && (
                      <div className="mt-1 font-medium text-signal-600">
                        [{it.incident_id}] {it.incident_title} ({it.appeals_count} обращ.)
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <>
                <div className="font-semibold">
                  Принято ({liveResult.appealId}) → {liveResult.department}
                </div>
                <div className="mt-1 text-ink-700">
                  <strong>Щит ПДн (скрыто {liveResult.piiCount}):</strong> {liveResult.maskedText}
                </div>
                {liveResult.statusNotice && (
                  <div className="mt-2 rounded-md border border-paper-200 bg-white px-2.5 py-2 font-medium text-ink-950">
                    {liveResult.statusNotice}
                  </div>
                )}
                <div className="mt-1.5 font-medium text-signal-600">
                  {liveResult.incidentTitle
                    ? `Привязано: ${liveResult.incidentTitle} (теперь ${liveResult.incidentCount} обращ.)`
                    : 'Записано как единичный сигнал.'}
                </div>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
};

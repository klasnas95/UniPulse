import React, { useState } from 'react';
import { FileSpreadsheet, Loader2, MessageSquarePlus, Send, Sparkles, Upload } from 'lucide-react';
import { api } from '../api';
import type { AnalysisResult } from '../types';

interface Props {
  onAnalysisReady: (res: AnalysisResult, message: string) => void;
  onLiveAdded: () => Promise<void>;
}

const QUICK_LIVE_SAMPLES = [
  {
    label: 'Сбой сети в ауд. 305 (+ПДн)',
    text: 'На третьей паре в кабинете 305 снова пропала сеть и не открывается UComplex! Мой номер +7 928 555-01-42, Иванов Алексей Петрович',
  },
  {
    label: 'Холодные батареи в ауд. 412',
    text: 'В 412 аудитории Главного корпуса совсем ледяные батареи, сидим в куртках',
  },
  {
    label: 'Очередь на турникетах',
    text: 'На центральном входе в Главный корпус не работают три турникета, огромная давка перед парой',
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
        `Обработан файл ${res.dataset_name}: ${res.summary.total_appeals} обращений → ${res.summary.total_incidents} групп проблем за ${res.summary.processing_seconds} с`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось обработать CSV');
    } finally {
      setLoading(false);
    }
  };

  const handlePreset = async (preset: 'demo' | 'holdout' | 'holdout_cp1251', label: string) => {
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
        incidentTitle: out.matched_incident ? `[${out.matched_incident.incident_id}] ${out.matched_incident.title}` : null,
        incidentCount: out.matched_incident ? out.matched_incident.appeals_count : 1,
        maskedText: out.appeal.text_masked,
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
      {/* Блок 1: Загрузка нового CSV (для проверки жюри) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mint-100 text-mint-600">
            <Upload className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-petrol-950">
              Загрузить новый CSV-набор
            </h2>
            <p className="text-xs text-slate-500">
              Автоопределение UTF-8 / Windows-1251, разделителей «,» / «;» и названий колонок
            </p>
          </div>
        </div>

        <form onSubmit={handleUpload} className="mt-4 space-y-3">
          <label className="block cursor-pointer rounded-xl border-2 border-dashed border-mint-200 bg-mint-50/60 p-4 text-center transition hover:border-mint-500">
            <FileSpreadsheet className="mx-auto h-7 w-7 text-mint-600" />
            <div className="mt-1.5 text-sm font-semibold text-petrol-900">
              {appealsFile ? appealsFile.name : 'Выберите файл appeals.csv'}
            </div>
            <div className="mt-0.5 text-xs text-slate-500">
              Колонки: ID, Дата, Текст, Корпус, Аудитория (или аналогичные)
            </div>
            <input
              type="file"
              accept=".csv,.txt"
              className="hidden"
              onChange={(e) => setAppealsFile(e.target.files?.[0] || null)}
            />
          </label>

          <label className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs">
            <span className="text-slate-700">
              {deptFile ? `Справочник: ${deptFile.name}` : 'Свой departments.csv (необязательно)'}
            </span>
            <span className="font-semibold text-mint-600">Выбрать</span>
            <input
              type="file"
              accept=".csv"
              className="hidden"
              onChange={(e) => setDeptFile(e.target.files?.[0] || null)}
            />
          </label>

          <label className="flex items-center gap-2.5 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={useLlm}
              onChange={(e) => setUseLlm(e.target.checked)}
              className="h-4 w-4 rounded accent-mint-600"
            />
            <span>
              Улучшать формулировки карточек через активную LLM (с авто-резервом без LLM)
            </span>
          </label>

          <button
            type="submit"
            disabled={!appealsFile || loading}
            className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl bg-petrol-900 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-petrol-800 disabled:opacity-45"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            Запустить анализ нового CSV
          </button>
        </form>

        {/* Быстрые встроенные наборы для демо */}
        <div className="mt-5 border-t border-slate-100 pt-4">
          <div className="text-xs font-semibold text-slate-600">
            Или переключить готовый проверочный набор:
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-3">
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('demo', 'Демо ЧГУ (345)')}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs transition hover:border-mint-500 hover:bg-mint-50"
            >
              <div className="font-semibold text-petrol-900">Демо ЧГУ</div>
              <div className="text-slate-500">345 обращений · UTF-8</div>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('holdout', 'Новый набор Holdout (150)')}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs transition hover:border-mint-500 hover:bg-mint-50"
            >
              <div className="font-semibold text-petrol-900">Новый набор (Holdout)</div>
              <div className="text-slate-500">150 незнакомых обращ.</div>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => handlePreset('holdout_cp1251', 'Excel Windows-1251')}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-left text-xs transition hover:border-mint-500 hover:bg-mint-50"
            >
              <div className="font-semibold text-petrol-900">Стресс-тест Excel</div>
              <div className="text-slate-500">cp1251 · «;» · др. колонки</div>
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-3 rounded-xl bg-rose-50 p-3 text-xs font-medium text-rose-800 ring-1 ring-rose-200">
            {error}
          </div>
        )}
      </section>

      {/* Блок 2: Живая подача нового обращения (аналог Telegram-бота на сайте) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-100 text-sky-700">
            <MessageSquarePlus className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-base font-bold text-petrol-950">
              Живая подача обращения
            </h2>
            <p className="text-xs text-slate-500">
              Тот же пайплайн, что и в Telegram-боте: ПДн скрываются и сигнал сразу попадает на дашборд
            </p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {QUICK_LIVE_SAMPLES.map((sample) => (
            <button
              key={sample.label}
              type="button"
              onClick={() => setLiveText(sample.text)}
              className="rounded-lg bg-mint-50 px-2.5 py-1 text-xs font-medium text-petrol-800 ring-1 ring-mint-200 transition hover:bg-mint-100"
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
            placeholder="Напишите обращение в свободной форме — можно добавить вымышленный телефон или ФИО, чтобы проверить Щит ПДн..."
            className="w-full rounded-xl border border-slate-300 bg-white p-3 text-sm text-petrol-950 placeholder:text-slate-400 focus:border-mint-500 focus:outline-none focus:ring-2 focus:ring-mint-500/20"
          />

          <div className="grid grid-cols-2 gap-2">
            <input
              type="text"
              value={liveBuilding}
              onChange={(e) => setLiveBuilding(e.target.value)}
              placeholder="Корпус (необязательно)"
              className="rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-mint-500 focus:outline-none"
            />
            <input
              type="text"
              value={liveRoom}
              onChange={(e) => setLiveRoom(e.target.value)}
              placeholder="Аудитория (необязательно)"
              className="rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-mint-500 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={liveSending || liveText.trim().length < 4}
            className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl bg-mint-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-mint-500 disabled:opacity-45"
          >
            {liveSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            Отправить в UniPulse
          </button>
        </form>

        {liveResult && (
          <div className="mt-4 rounded-xl bg-emerald-50 p-3.5 text-xs text-emerald-950 ring-1 ring-emerald-200">
            <div className="font-semibold">
              Принято ({liveResult.appealId}) → {liveResult.department}
            </div>
            <div className="mt-1 text-emerald-900">
              <strong>Очищенный текст (Щит ПДн, скрыто {liveResult.piiCount}):</strong>{' '}
              {liveResult.maskedText}
            </div>
            <div className="mt-1.5 font-medium text-petrol-900">
              {liveResult.incidentTitle
                ? `Привязано к инциденту: ${liveResult.incidentTitle} (теперь ${liveResult.incidentCount} обращ.)`
                : 'Записано как единичный сигнал (на дашборде обновлено).'}
            </div>
          </div>
        )}
      </section>
    </div>
  );
};

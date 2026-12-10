import React, { useEffect, useState } from 'react';
import { CheckCircle2, Cloud, Cpu, HardDrive, Loader2, PlugZap, Save, ShieldCheck, XCircle } from 'lucide-react';
import { api } from '../api';
import type { LLMProvider, LLMSettingsPublic } from '../types';

const PROVIDERS: {
  id: LLMProvider;
  title: string;
  desc: string;
  icon: React.ReactNode;
}[] = [
  {
    id: 'cloud_api',
    title: 'Облачный API (по умолчанию)',
    desc: 'Любой OpenAI-совместимый API: ClaudeHub, OpenRouter, DeepSeek, ProxyAPI. Можно поменять URL и ключ прямо здесь.',
    icon: <Cloud className="h-5 w-5" />,
  },
  {
    id: 'strata_local',
    title: 'Локальная Strata (Qwen4 · ПК)',
    desc: 'Запасной режим на домашней RTX 3080 Ti (~100 ток/с). Данные не покидают контур вуза (152-ФЗ).',
    icon: <Cpu className="h-5 w-5" />,
  },
  {
    id: 'embedded_local',
    title: 'Встроенная модель (профиль Full)',
    desc: 'Компактная GGUF-модель внутри контейнера без внешних серверов.',
    icon: <HardDrive className="h-5 w-5" />,
  },
  {
    id: 'extractive_fallback',
    title: 'Автономный режим без LLM',
    desc: 'Мгновенная фактологическая сборка карточек из кластеров — 0 галлюцинаций, работает даже без сети.',
    icon: <ShieldCheck className="h-5 w-5" />,
  },
];

export const SettingsTab: React.FC<{ onSaved: (msg: string) => void }> = ({ onSaved }) => {
  const [cfg, setCfg] = useState<LLMSettingsPublic | null>(null);
  const [cloudKeyInput, setCloudKeyInput] = useState('');
  const [strataKeyInput, setStrataKeyInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

  useEffect(() => {
    api.getSettings().then(setCfg).catch(() => {});
  }, []);

  if (!cfg) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 text-center text-sm text-slate-500">
        Загрузка настроек ИИ...
      </div>
    );
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload: Partial<LLMSettingsPublic> = {
        provider: cfg.provider,
        cloud_api_base_url: cfg.cloud_api_base_url,
        cloud_api_model: cfg.cloud_api_model,
        strata_api_base_url: cfg.strata_api_base_url,
        strata_api_model: cfg.strata_api_model,
        embedding_model: cfg.embedding_model,
        cluster_threshold: cfg.cluster_threshold,
        time_window_days: cfg.time_window_days,
        auto_fallback: cfg.auto_fallback,
      };
      if (cloudKeyInput.trim()) payload.cloud_api_key = cloudKeyInput.trim();
      if (strataKeyInput.trim()) payload.strata_api_key = strataKeyInput.trim();

      const updated = await api.updateSettings(payload);
      setCfg(updated);
      setCloudKeyInput('');
      setStrataKeyInput('');
      onSaved(`Настройки сохранены. Активный режим ИИ: ${updated.provider}`);
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await api.testConnection(cfg.provider);
      setTestResult({ ok: res.ok, message: res.message });
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : 'Ошибка проверки соединения',
      });
    } finally {
      setTesting(false);
    }
  };

  return (
    <form onSubmit={handleSave} className="space-y-4">
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-base font-bold text-petrol-950">
              Переключатель режима ИИ
            </h2>
            <p className="text-xs text-slate-500">
              Профиль сборки: <span className="font-mono font-semibold">{cfg.profile}</span> ·
              Ключи безопасно хранятся на сервере и не отображаются полностью
            </p>
          </div>

          <button
            type="button"
            disabled={testing}
            onClick={handleTest}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-mint-500/40 bg-mint-50 px-3 py-1.5 text-xs font-semibold text-petrol-900 transition hover:bg-mint-100"
          >
            {testing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <PlugZap className="h-3.5 w-3.5 text-mint-600" />}
            Проверить соединение
          </button>
        </div>

        <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
          {PROVIDERS.map((p) => {
            const active = cfg.provider === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => setCfg({ ...cfg, provider: p.id })}
                className={`rounded-xl p-3.5 text-left transition ring-1 ${
                  active
                    ? 'bg-petrol-900 text-white ring-petrol-900'
                    : 'bg-slate-50/80 text-petrol-950 ring-slate-200 hover:bg-mint-50'
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className={active ? 'text-mint-200' : 'text-mint-600'}>{p.icon}</span>
                  <span className="text-sm font-bold">{p.title}</span>
                </div>
                <p className={`mt-1.5 text-xs leading-relaxed ${active ? 'text-mint-100/85' : 'text-slate-600'}`}>
                  {p.desc}
                </p>
              </button>
            );
          })}
        </div>

        {testResult && (
          <div
            className={`mt-3 flex items-start gap-2 rounded-xl p-3 text-xs ring-1 ${
              testResult.ok
                ? 'bg-emerald-50 text-emerald-900 ring-emerald-200'
                : 'bg-rose-50 text-rose-900 ring-rose-200'
            }`}
          >
            {testResult.ok ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
            ) : (
              <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            )}
            <span>{testResult.message}</span>
          </div>
        )}
      </section>

      {/* Параметры Облачного API и Локальной Strata */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
          <h3 className="font-display text-sm font-bold text-petrol-950">
            1. Облачный API (OpenAI-совместимый)
          </h3>
          <Field label="Base URL">
            <input
              type="text"
              value={cfg.cloud_api_base_url}
              onChange={(e) => setCfg({ ...cfg, cloud_api_base_url: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field label={`API-ключ (${cfg.cloud_api_key_set ? `установлен: ${cfg.cloud_api_key}` : 'не задан'})`}>
            <input
              type="password"
              value={cloudKeyInput}
              onChange={(e) => setCloudKeyInput(e.target.value)}
              placeholder="Вставьте новый ключ, чтобы заменить..."
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field label="ID модели">
            <input
              type="text"
              value={cfg.cloud_api_model}
              onChange={(e) => setCfg({ ...cfg, cloud_api_model: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
          <h3 className="font-display text-sm font-bold text-petrol-950">
            2. Локальная Strata на ПК (запасной №1)
          </h3>
          <Field label="Base URL (если порт изменится после перезагрузки ПК — просто обновите здесь)">
            <input
              type="text"
              value={cfg.strata_api_base_url}
              onChange={(e) => setCfg({ ...cfg, strata_api_base_url: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field label={`Ключ Strata (${cfg.strata_api_key_set ? `установлен: ${cfg.strata_api_key}` : 'не задан'})`}>
            <input
              type="password"
              value={strataKeyInput}
              onChange={(e) => setStrataKeyInput(e.target.value)}
              placeholder="Вставьте новый ключ Strata при необходимости..."
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field label="ID локальной модели">
            <input
              type="text"
              value={cfg.strata_api_model}
              onChange={(e) => setCfg({ ...cfg, strata_api_model: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
        </section>
      </div>

      {/* Параметры кластеризации и страховки */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`Порог объединения кластеров: ${cfg.cluster_threshold.toFixed(2)}`}>
            <input
              type="range"
              min="0.25"
              max="0.70"
              step="0.01"
              value={cfg.cluster_threshold}
              onChange={(e) => setCfg({ ...cfg, cluster_threshold: Number(e.target.value) })}
              className="w-full accent-mint-600"
            />
            <div className="flex justify-between text-[11px] text-slate-500">
              <span>Строже (меньше склеек)</span>
              <span>Мягче (крупнее группы)</span>
            </div>
          </Field>

          <Field label="Модель эмбеддингов (русский язык)">
            <select
              value={cfg.embedding_model}
              onChange={(e) => setCfg({ ...cfg, embedding_model: e.target.value })}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 font-mono text-xs"
            >
              <option value="sergeyzh/rubert-mini-frida">sergeyzh/rubert-mini-frida (быстрая, 129 МБ)</option>
              <option value="deepvk/USER-bge-m3">deepvk/USER-bge-m3 (максимальная точность, GPU)</option>
            </select>
          </Field>
        </div>

        <label className="flex items-center gap-2.5 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={cfg.auto_fallback}
            onChange={(e) => setCfg({ ...cfg, auto_fallback: e.target.checked })}
            className="h-4 w-4 rounded accent-mint-600"
          />
          <span>
            Авто-резерв: если облачный API недоступен → автоматически пробовать Strata → затем фактологический режим без LLM
          </span>
        </label>

        <button
          type="submit"
          disabled={saving}
          className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-petrol-900 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-petrol-800 disabled:opacity-50"
        >
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Сохранить настройки ИИ
        </button>
      </section>
    </form>
  );
};

const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <label className="block space-y-1">
    <span className="block text-xs font-medium text-slate-600">{label}</span>
    {children}
  </label>
);

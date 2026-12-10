import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cloud,
  Cpu,
  HardDrive,
  Loader2,
  PlugZap,
  RefreshCw,
  Save,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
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
    desc: 'Любой OpenAI-совместимый API (ClaudeHub, OpenRouter, DeepSeek). URL, ключ и модель меняются прямо здесь.',
    icon: <Cloud className="h-5 w-5" />,
  },
  {
    id: 'strata_local',
    title: 'Локальная Strata (Qwen4 · ПК)',
    desc: 'Запасной режим на вашей RTX 3080 Ti (~100 ток/с). Данные не покидают контур вуза (152-ФЗ).',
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
    desc: 'Мгновенная фактологическая сборка карточек из кластеров — 0 галлюцинаций, работает даже без интернета.',
    icon: <ShieldCheck className="h-5 w-5" />,
  },
];

const QUICK_CLOUD_MODELS = [
  'claude-sonnet-5-5',
  'Qwen-3.8-Max',
  'claude-haiku-5-5',
  'deepseek-v4.1-flash',
  'gpt-6-luna',
];

export const SettingsTab: React.FC<{ onSaved: (msg: string) => void }> = ({ onSaved }) => {
  const [cfg, setCfg] = useState<LLMSettingsPublic | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [cloudKeyInput, setCloudKeyInput] = useState('');
  const [strataKeyInput, setStrataKeyInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [liveModels, setLiveModels] = useState<string[]>([]);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

  const loadSettings = useCallback(async () => {
    setLoadErr(null);
    try {
      const data = await api.getSettings();
      setCfg(data);
    } catch (err) {
      setLoadErr(
        err instanceof Error
          ? err.message
          : 'Сервер UniPulse не отвечает. Убедитесь, что запущен 1_ЗАПУСТИТЬ_САЙТ.bat.',
      );
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  if (loadErr) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-center">
        <div className="text-sm font-bold text-rose-900">Не удалось загрузить настройки ИИ</div>
        <p className="mt-1 text-xs text-rose-800">{loadErr}</p>
        <button
          type="button"
          onClick={loadSettings}
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-petrol-900 px-4 py-2 text-xs font-semibold text-white"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Повторить загрузку
        </button>
      </div>
    );
  }

  if (!cfg) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white p-10 text-sm text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin text-mint-600" />
        Загрузка настроек ИИ...
      </div>
    );
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setTestResult(null);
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
      onSaved(`Настройки сохранены · Режим: ${updated.provider}`);
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : 'Не удалось сохранить настройки',
      });
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (providerOverride?: LLMProvider) => {
    const target = providerOverride || cfg.provider;
    setTesting(true);
    setTestResult(null);
    try {
      // Сначала сохраняем текущие URL/модель, чтобы проверка шла по свежим полям
      const preSave: Partial<LLMSettingsPublic> = {
        provider: target,
        cloud_api_base_url: cfg.cloud_api_base_url,
        cloud_api_model: cfg.cloud_api_model,
        strata_api_base_url: cfg.strata_api_base_url,
        strata_api_model: cfg.strata_api_model,
      };
      if (cloudKeyInput.trim()) preSave.cloud_api_key = cloudKeyInput.trim();
      if (strataKeyInput.trim()) preSave.strata_api_key = strataKeyInput.trim();
      const updated = await api.updateSettings(preSave);
      setCfg(updated);

      const res = await api.testConnection(target);
      setTestResult({ ok: res.ok, message: res.message });
      if (res.models && res.models.length > 0 && target === 'cloud_api') {
        setLiveModels(res.models);
      }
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
      <section className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-base font-bold text-petrol-950">
              Переключатель режима ИИ
            </h2>
            <p className="text-xs text-slate-500">
              Профиль: <span className="font-mono font-semibold">{cfg.profile}</span> · Секретные ключи маскируются на сервере
            </p>
          </div>

          <button
            type="button"
            disabled={testing}
            onClick={() => handleTest()}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl bg-mint-100 px-3.5 py-1.5 text-xs font-semibold text-petrol-950 transition hover:bg-mint-200 disabled:opacity-50"
          >
            {testing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-mint-600" />
            ) : (
              <PlugZap className="h-3.5 w-3.5 text-mint-600" />
            )}
            Проверить соединение и модели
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
                className={`rounded-xl border p-3.5 text-left transition ${
                  active
                    ? 'border-petrol-900 bg-petrol-900 text-white'
                    : 'border-slate-200 bg-slate-50/70 text-petrol-950 hover:border-mint-500/50 hover:bg-mint-50'
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className={active ? 'text-mint-200' : 'text-mint-600'}>{p.icon}</span>
                  <span className="text-sm font-bold">{p.title}</span>
                </div>
                <p
                  className={`mt-1.5 text-xs leading-relaxed ${
                    active ? 'text-mint-100/85' : 'text-slate-600'
                  }`}
                >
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
                ? 'bg-emerald-50 text-emerald-950 ring-emerald-200'
                : 'bg-rose-50 text-rose-950 ring-rose-200'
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
        <section className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
          <h3 className="font-display text-sm font-bold text-petrol-950">
            Облачный API (OpenAI-совместимый)
          </h3>
          <Field label="Base URL">
            <input
              type="text"
              value={cfg.cloud_api_base_url}
              onChange={(e) => setCfg({ ...cfg, cloud_api_base_url: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field
            label={`API-ключ (${cfg.cloud_api_key_set ? `установлен: ${cfg.cloud_api_key}` : 'не задан'})`}
          >
            <input
              type="password"
              value={cloudKeyInput}
              onChange={(e) => setCloudKeyInput(e.target.value)}
              placeholder="Вставьте новый ключ, если хотите заменить..."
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

          {/* Быстрый выбор модели кликом */}
          <div>
            <div className="text-[11px] font-medium text-slate-500">
              {liveModels.length > 0
                ? `Онлайн-модели с API (${liveModels.length}) — нажмите, чтобы выбрать:`
                : 'Быстрый выбор популярных моделей ClaudeHub:'}
            </div>
            <div className="mt-1.5 flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
              {(liveModels.length > 0 ? liveModels : QUICK_CLOUD_MODELS).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setCfg({ ...cfg, cloud_api_model: m })}
                  className={`rounded-lg px-2 py-1 font-mono text-[11px] transition ${
                    cfg.cloud_api_model === m
                      ? 'bg-petrol-900 font-semibold text-white'
                      : 'bg-mint-50 text-petrol-900 hover:bg-mint-100'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
          <h3 className="font-display text-sm font-bold text-petrol-950">
            Локальная Strata на ПК (запасной №1)
          </h3>
          <Field label="Base URL (если порт изменится после перезагрузки ПК — просто обновите здесь)">
            <input
              type="text"
              value={cfg.strata_api_base_url}
              onChange={(e) => setCfg({ ...cfg, strata_api_base_url: e.target.value })}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-xs"
            />
          </Field>
          <Field
            label={`Ключ Strata (${cfg.strata_api_key_set ? `установлен: ${cfg.strata_api_key}` : 'не задан'})`}
          >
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
          <button
            type="button"
            disabled={testing}
            onClick={() => handleTest('strata_local')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-petrol-900 hover:bg-mint-50"
          >
            <Cpu className="h-3.5 w-3.5 text-mint-600" />
            Проверить локальную Strata
          </button>
        </section>
      </div>

      {/* Параметры кластеризации и авто-резерва */}
      <section className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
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
              <option value="sergeyzh/rubert-mini-frida">
                sergeyzh/rubert-mini-frida (быстрая, 129 МБ)
              </option>
              <option value="deepvk/USER-bge-m3">
                deepvk/USER-bge-m3 (максимальная точность, GPU)
              </option>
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
            Авто-резерв: при сбое облачного API пробовать Strata, затем автономный режим без LLM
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

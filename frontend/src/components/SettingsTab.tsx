import React, { useCallback, useEffect, useState } from 'react';
import { Check, Loader2, PlugZap, RefreshCw, Save, X } from 'lucide-react';
import { api } from '../api';
import type { LLMProvider, LLMSettingsPublic } from '../types';

const PROVIDERS: { id: LLMProvider; title: string; desc: string }[] = [
  {
    id: 'strata_local',
    title: 'Локальная Strata (ПК)',
    desc: 'Приоритетный режим на ПК (152-ФЗ — данные не уходят наружу). Если не запущена — автопереход на API.',
  },
  {
    id: 'cloud_api',
    title: 'Облачный API',
    desc: 'Автоматический резерв №1 (или ручной основной режим): ClaudeHub, OpenRouter, DeepSeek.',
  },
  {
    id: 'embedded_local',
    title: 'Встроенная модель (Full)',
    desc: 'Локальный GGUF-файл внутри контейнера без внешних серверов.',
  },
  {
    id: 'extractive_fallback',
    title: 'Автономный без LLM',
    desc: 'Мгновенная фактологическая сборка карточек без сети и галлюцинаций.',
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
          : 'Сервер UniPulse не отвечает. Запустите 1_ЗАПУСТИТЬ_САЙТ.bat.',
      );
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  if (loadErr) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-center">
        <div className="text-sm font-semibold text-rose-950">Не удалось загрузить настройки ИИ</div>
        <p className="mt-1 text-xs text-rose-800">{loadErr}</p>
        <button
          type="button"
          onClick={loadSettings}
          className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-ink-900 px-4 py-2 text-xs font-semibold text-white"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Повторить
        </button>
      </div>
    );
  }

  if (!cfg) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-xl border border-paper-200 bg-white p-10 text-sm text-ink-500">
        <Loader2 className="h-4 w-4 animate-spin text-signal-500" />
        Загрузка настроек...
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
      onSaved(`Сохранено · Режим ИИ: ${updated.provider}`);
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : 'Ошибка сохранения',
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
    <form onSubmit={handleSave} className="mx-auto max-w-5xl space-y-4">
      <section className="rounded-xl border border-paper-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-200 px-5 py-4">
          <div>
            <h2 className="font-display text-base font-bold text-ink-950">Режим работы ИИ</h2>
            <p className="mt-0.5 font-mono text-[11px] text-ink-400">
              профиль: {cfg.profile} · ключи хранятся на сервере и маскируются
            </p>
          </div>

          <button
            type="button"
            disabled={testing}
            onClick={() => handleTest()}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-paper-200 bg-paper-50 px-3 py-1.5 text-xs font-semibold text-ink-900 transition hover:border-ink-900 disabled:opacity-50"
          >
            {testing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-signal-500" />
            ) : (
              <PlugZap className="h-3.5 w-3.5 text-signal-600" />
            )}
            Проверить соединение и модели
          </button>
        </div>

        <div className="grid divide-y divide-paper-200 sm:grid-cols-2 sm:divide-x sm:divide-y-0">
          {PROVIDERS.map((p, idx) => {
            const active = cfg.provider === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => setCfg({ ...cfg, provider: p.id })}
                className={`p-4 text-left transition ${idx >= 2 ? 'sm:border-t sm:border-paper-200' : ''} ${
                  active ? 'bg-ink-900 text-white' : 'bg-white text-ink-900 hover:bg-paper-50'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold">{p.title}</span>
                  <span
                    className={`h-2 w-2 rounded-full ${
                      active ? 'bg-teal-300' : 'bg-paper-200'
                    }`}
                  />
                </div>
                <p className={`mt-1 text-xs leading-relaxed ${active ? 'text-white/70' : 'text-ink-500'}`}>
                  {p.desc}
                </p>
              </button>
            );
          })}
        </div>

        {testResult && (
          <div
            className={`flex items-start gap-2 border-t px-5 py-3 text-xs ${
              testResult.ok
                ? 'border-signal-500/20 bg-signal-50 text-ink-900'
                : 'border-rose-200 bg-rose-50 text-rose-900'
            }`}
          >
            {testResult.ok ? (
              <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-600" />
            ) : (
              <X className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-alert" />
            )}
            <span>{testResult.message}</span>
          </div>
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="min-w-0 space-y-3 rounded-xl border border-paper-200 bg-white p-5">
          <h3 className="font-display text-sm font-bold text-ink-950">Облачный API (авто-резерв)</h3>
          <Field label="Base URL">
            <input
              type="text"
              value={cfg.cloud_api_base_url}
              onChange={(e) => setCfg({ ...cfg, cloud_api_base_url: e.target.value })}
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>
          <Field
            label={`API-ключ (${cfg.cloud_api_key_set ? `задан: ${cfg.cloud_api_key}` : 'не задан'})`}
          >
            <input
              type="password"
              value={cloudKeyInput}
              onChange={(e) => setCloudKeyInput(e.target.value)}
              placeholder="Вставьте новый ключ, чтобы заменить..."
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>
          <Field label="ID модели">
            <input
              type="text"
              value={cfg.cloud_api_model}
              onChange={(e) => setCfg({ ...cfg, cloud_api_model: e.target.value })}
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>

          <div>
            <div className="text-[11px] text-ink-400">
              {liveModels.length > 0 ? `Доступно онлайн (${liveModels.length}):` : 'Быстрый выбор:'}
            </div>
            <div className="mt-1.5 flex max-h-24 flex-wrap gap-1.5 overflow-y-auto">
              {(liveModels.length > 0 ? liveModels : QUICK_CLOUD_MODELS).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setCfg({ ...cfg, cloud_api_model: m })}
                  className={`rounded-md border px-2 py-1 font-mono text-[11px] transition ${
                    cfg.cloud_api_model === m
                      ? 'border-ink-900 bg-ink-900 text-white'
                      : 'border-paper-200 bg-paper-50 text-ink-800 hover:border-ink-900'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="min-w-0 space-y-3 rounded-xl border border-paper-200 bg-white p-5">
          <h3 className="font-display text-sm font-bold text-ink-950">
            Локальная Strata на ПК (приоритет №1)
          </h3>
          <Field label="Base URL (обновите порт, если он сменится после перезагрузки ПК)">
            <input
              type="text"
              value={cfg.strata_api_base_url}
              onChange={(e) => setCfg({ ...cfg, strata_api_base_url: e.target.value })}
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>
          <Field
            label={`Ключ Strata (${cfg.strata_api_key_set ? `задан: ${cfg.strata_api_key}` : 'не задан'})`}
          >
            <input
              type="password"
              value={strataKeyInput}
              onChange={(e) => setStrataKeyInput(e.target.value)}
              placeholder="Вставьте новый ключ при необходимости..."
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>
          <Field label="ID локальной модели">
            <input
              type="text"
              value={cfg.strata_api_model}
              onChange={(e) => setCfg({ ...cfg, strata_api_model: e.target.value })}
              className="w-full rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs focus:border-ink-900 focus:bg-white focus:outline-none"
            />
          </Field>
          <button
            type="button"
            disabled={testing}
            onClick={() => handleTest('strata_local')}
            className="rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 text-xs font-semibold text-ink-900 transition hover:border-ink-900"
          >
            Проверить локальную Strata
          </button>
        </section>
      </div>

      <section className="space-y-3 rounded-xl border border-paper-200 bg-white p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`Порог кластеризации: ${cfg.cluster_threshold.toFixed(2)}`}>
            <input
              type="range"
              min="0.25"
              max="0.70"
              step="0.01"
              value={cfg.cluster_threshold}
              onChange={(e) => setCfg({ ...cfg, cluster_threshold: Number(e.target.value) })}
              className="w-full accent-ink-900"
            />
            <div className="flex justify-between font-mono text-[10px] text-ink-400">
              <span>0.25 строже</span>
              <span>0.70 мягче</span>
            </div>
          </Field>

          <Field label="Модель эмбеддингов">
            <select
              value={cfg.embedding_model}
              onChange={(e) => setCfg({ ...cfg, embedding_model: e.target.value })}
              className="w-full min-w-0 max-w-full truncate rounded-lg border border-paper-200 bg-paper-50 px-3 py-2 font-mono text-xs"
            >
              <option value="sergeyzh/rubert-mini-frida">
                sergeyzh/rubert-mini-frida (быстрая, 129 МБ)
              </option>
              <option value="deepvk/USER-bge-m3">deepvk/USER-bge-m3 (GPU, макс. точность)</option>
            </select>
          </Field>
        </div>

        <label className="flex items-center gap-2.5 text-xs text-ink-700">
          <input
            type="checkbox"
            checked={cfg.auto_fallback}
            onChange={(e) => setCfg({ ...cfg, auto_fallback: e.target.checked })}
            className="h-4 w-4 rounded accent-signal-500"
          />
          <span>Авто-резерв: если локальная Strata не подключена, автоматически пробовать Облачный API, затем автономный режим</span>
        </label>

        <button
          type="submit"
          disabled={saving}
          className="inline-flex min-h-[42px] items-center gap-2 rounded-lg bg-ink-900 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-ink-800 disabled:opacity-50"
        >
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Сохранить настройки
        </button>
      </section>
    </form>
  );
};

const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <label className="block space-y-1">
    <span className="block text-xs text-ink-500">{label}</span>
    {children}
  </label>
);

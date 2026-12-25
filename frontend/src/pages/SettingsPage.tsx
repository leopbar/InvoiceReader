import React, { useEffect, useState } from 'react';
import { Loader2, ShieldAlert, KeyRound, Eye, EyeOff, CheckCircle2, Cpu, Gauge, LifeBuoy, Save, PlugZap, Trash2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuth } from '../context/AuthContext';
import {
  getLLMSettings,
  updateLLMSettings,
  testLLMKey,
  type LLMModelOption,
  type LLMSettings,
} from '../services/api';

const EFFORT_HELP: Record<string, string> = {
  low: 'Fastest and cheapest. Fine for clean, single-page digital invoices.',
  medium: 'Recommended default. Good accuracy on most invoices.',
  high: 'More careful reading. Use for dense or multi-page invoices.',
  xhigh: 'Very thorough. Slower; for hard scans and complex layouts.',
  max: 'Maximum reasoning. Slowest and most expensive.',
};

const errorText = (err: any, fallback: string) => err?.response?.data?.detail || err?.message || fallback;

export default function SettingsPage() {
  const { isAdmin } = useAuth();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  const [models, setModels] = useState<LLMModelOption[]>([]);
  const [effortLevels, setEffortLevels] = useState<string[]>([]);
  const [current, setCurrent] = useState<LLMSettings | null>(null);

  const [model, setModel] = useState('claude-opus-5-5');
  const [effort, setEffort] = useState('medium');
  const [fallbackModel, setFallbackModel] = useState<string>('claude-sonnet-5-5');
  const [apiKey, setApiKey] = useState('');
  const [showKey, setShowKey] = useState(false);

  useEffect(() => {
    if (!isAdmin) return;
    (async () => {
      try {
        const res = await getLLMSettings();
        setModels(res.models);
        setEffortLevels(res.effort_levels);
        applySettings(res.settings);
      } catch (err) {
        toast.error(errorText(err, 'Failed to load settings'));
      } finally {
        setLoading(false);
      }
    })();
  }, [isAdmin]);

  const applySettings = (s: LLMSettings) => {
    setCurrent(s);
    setModel(s.model);
    setEffort(s.effort);
    setFallbackModel(s.fallback_model ?? 'none');
  };

  const chooseModel = (id: string) => {
    setModel(id);
    if (fallbackModel === id) setFallbackModel('none'); // the list below no longer offers it
  };

  const handleSave = async (e?: React.FormEvent, clearKey = false) => {
    e?.preventDefault();
    setSaving(true);
    try {
      const res = await updateLLMSettings({
        model,
        effort,
        fallback_model: fallbackModel === 'none' ? null : fallbackModel,
        api_key: apiKey.trim() || undefined,
        clear_api_key: clearKey,
      });
      applySettings(res.settings);
      setApiKey('');
      toast.success(clearKey ? 'Stored API key removed' : 'Settings saved');
    } catch (err) {
      toast.error(errorText(err, 'Failed to save settings'));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    try {
      const res = await testLLMKey({ api_key: apiKey.trim() || undefined, model });
      toast.success(`Connected — ${res.display_name} is available`);
    } catch (err) {
      toast.error(errorText(err, 'Connection test failed'));
    } finally {
      setTesting(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-red-500">
        <ShieldAlert size={60} className="mb-4" />
        <h2 className="text-2xl font-bold">Access Denied</h2>
        <p className="text-gray-500 mt-2">You must be an administrator to view this page.</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex justify-center py-20">
        <Loader2 className="animate-spin text-blue-500" size={40} />
      </div>
    );
  }

  const dirty =
    !!apiKey.trim() ||
    model !== current?.model ||
    effort !== current?.effort ||
    fallbackModel !== (current?.fallback_model ?? 'none');

  return (
    <form onSubmit={handleSave} className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">AI Model Settings</h1>
        <p className="text-gray-500 mt-1">Choose the Claude model that extracts invoice data and manage the Anthropic API key.</p>
      </div>

      {/* Model */}
      <section className="bg-white rounded-xl border shadow-sm p-6 space-y-4">
        <div className="flex items-center space-x-2 text-gray-900 font-semibold">
          <Cpu size={18} className="text-blue-600" />
          <h2>Extraction model</h2>
        </div>
        <div className="grid sm:grid-cols-2 gap-3">
          {models.map(m => (
            <label
              key={m.id}
              className={`relative cursor-pointer rounded-lg border p-4 transition-colors ${
                model === m.id ? 'border-blue-500 bg-blue-50 ring-1 ring-blue-500' : 'border-gray-200 hover:border-blue-300'
              }`}
            >
              <input type="radio" name="model" value={m.id} checked={model === m.id} onChange={() => chooseModel(m.id)} className="sr-only" />
              <div className="flex items-start justify-between">
                <div>
                  <div className="font-medium text-gray-900">{m.label}</div>
                  <div className="text-xs font-mono text-gray-400 mt-0.5">{m.id}</div>
                </div>
                {model === m.id && <CheckCircle2 size={18} className="text-blue-600 shrink-0" />}
              </div>
              <p className="text-sm text-gray-500 mt-2">{m.description}</p>
            </label>
          ))}
        </div>
      </section>

      {/* Effort + fallback */}
      <section className="bg-white rounded-xl border shadow-sm p-6 grid sm:grid-cols-2 gap-6">
        <div className="space-y-2">
          <div className="flex items-center space-x-2 text-gray-900 font-semibold">
            <Gauge size={18} className="text-blue-600" />
            <h2>Effort</h2>
          </div>
          <select
            value={effort}
            onChange={e => setEffort(e.target.value)}
            className="w-full border border-gray-300 rounded-lg px-3 py-2 focus:ring-2 focus:ring-blue-500 focus:outline-none bg-white"
          >
            {effortLevels.map(level => (
              <option key={level} value={level}>
                {level}{level === 'medium' ? ' (default)' : ''}
              </option>
            ))}
          </select>
          <p className="text-sm text-gray-500">{EFFORT_HELP[effort]}</p>
        </div>

        <div className="space-y-2">
          <div className="flex items-center space-x-2 text-gray-900 font-semibold">
            <LifeBuoy size={18} className="text-blue-600" />
            <h2>Fallback model</h2>
          </div>
          <select
            value={fallbackModel}
            onChange={e => setFallbackModel(e.target.value)}
            className="w-full border border-gray-300 rounded-lg px-3 py-2 focus:ring-2 focus:ring-blue-500 focus:outline-none bg-white"
          >
            <option value="none">No fallback</option>
            {models.filter(m => m.id !== model).map(m => (
              <option key={m.id} value={m.id}>{m.label}</option>
            ))}
          </select>
          <p className="text-sm text-gray-500">Used once if the main model is overloaded or unavailable.</p>
        </div>
      </section>

      {/* API key */}
      <section className="bg-white rounded-xl border shadow-sm p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center space-x-2 text-gray-900 font-semibold">
            <KeyRound size={18} className="text-blue-600" />
            <h2>Anthropic API key</h2>
          </div>
          {current && (
            <span
              className={`text-xs font-medium px-2.5 py-1 rounded-full ${
                current.api_key_set ? 'bg-green-50 text-green-700' : 'bg-amber-50 text-amber-700'
              }`}
            >
              {current.api_key_source === 'database' && `Stored key ${current.api_key_hint ?? ''}`}
              {current.api_key_source === 'environment' && `Using server environment key ${current.api_key_hint ?? ''}`}
              {current.api_key_source === 'none' && 'No key configured'}
            </span>
          )}
        </div>

        <div className="relative">
          <input
            type={showKey ? 'text' : 'password'}
            value={apiKey}
            onChange={e => setApiKey(e.target.value)}
            placeholder={current?.api_key_set ? 'Enter a new key to replace the current one' : 'sk-ant-...'}
            autoComplete="off"
            spellCheck={false}
            className="w-full border border-gray-300 rounded-lg pl-3 pr-10 py-2 font-mono text-sm focus:ring-2 focus:ring-blue-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => setShowKey(v => !v)}
            className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-gray-400 hover:text-gray-600"
            title={showKey ? 'Hide key' : 'Show key'}
          >
            {showKey ? <EyeOff size={16} /> : <Eye size={16} />}
          </button>
        </div>
        <p className="text-xs text-gray-500">
          The key is encrypted before it is stored and is never sent back to the browser. A key saved here takes precedence over
          the server's ANTHROPIC_API_KEY variable.
        </p>

        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={handleTest}
            disabled={testing || (!apiKey.trim() && !current?.api_key_set)}
            className="inline-flex items-center space-x-2 px-4 py-2 rounded-lg border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50"
          >
            {testing ? <Loader2 size={16} className="animate-spin" /> : <PlugZap size={16} />}
            <span>Test connection</span>
          </button>
          {current?.api_key_source === 'database' && (
            <button
              type="button"
              onClick={() => {
                if (window.confirm('Remove the stored API key? Extraction will use the server environment key, if any.')) {
                  handleSave(undefined, true);
                }
              }}
              className="inline-flex items-center space-x-2 px-4 py-2 rounded-lg border border-red-200 text-red-600 hover:bg-red-50"
            >
              <Trash2 size={16} />
              <span>Remove stored key</span>
            </button>
          )}
        </div>
      </section>

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={saving || !dirty}
          className="inline-flex items-center space-x-2 px-5 py-2.5 rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700 disabled:opacity-50"
        >
          {saving ? <Loader2 size={18} className="animate-spin" /> : <Save size={18} />}
          <span>Save settings</span>
        </button>
      </div>
    </form>
  );
}

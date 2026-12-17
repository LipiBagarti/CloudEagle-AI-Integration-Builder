import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Cpu,
  KeyRound,
  Users,
  ShieldAlert,
  Repeat,
  FileText,
  Server,
  Sparkles,
  Check,
  Loader2,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { AI_MODELS, LANGUAGES } from '../data/demoIntegrations';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SecurityAlert, SelectInput } from '../components/ui';

const MODULE_OPTIONS = [
  {
    key: 'apiClient',
    title: 'API Client',
    description: 'Typed httpx session client with connection pooling, timeouts, and rate-limit pacing.',
    icon: Server,
    fileMap: { python: 'client.py', typescript: 'src/client.ts', go: 'client.go' },
  },
  {
    key: 'authSetup',
    title: 'Authentication Setup',
    description: 'OAuth 2.0 / Bearer token lifecycle, env-var credential loading, and automatic refresh.',
    icon: KeyRound,
    fileMap: { python: 'auth.py', typescript: 'src/auth.ts', go: 'client.go' },
  },
  {
    key: 'usersUsage',
    title: 'Retrieve Users and Usage Data',
    description: 'Extracts provisioned seats, active licenses, and normalized usage telemetry.',
    icon: Users,
    fileMap: { python: 'users.py, usage.py', typescript: 'src/usersUsage.ts', go: 'users_usage.go' },
  },
  {
    key: 'errorHandling',
    title: 'Error Handling',
    description: 'Respects 429 Retry-After headers, exponential backoff on 5xx, and fail-fast on 401.',
    icon: ShieldAlert,
    fileMap: { python: 'exceptions.py', typescript: 'src/errors.ts', go: 'client.go' },
  },
  {
    key: 'pagination',
    title: 'Pagination',
    description: 'Cycle-safe cursor and next_page_token traversal across multi-page collections.',
    icon: Repeat,
    fileMap: { python: 'pagination.py', typescript: 'src/pagination.ts', go: 'users_usage.go' },
  },
  {
    key: 'logging',
    title: 'Logging',
    description: 'Structured JSON telemetry with automatic secret, token, and credential redaction.',
    icon: FileText,
    fileMap: { python: 'logger.py', typescript: 'src/logger.ts', go: 'users_usage.go' },
  },
];

export function ConfigurePage() {
  const { activeProject, updateProjectConfig } = useIntegrations();
  const navigate = useNavigate();
  const [isSaving, setIsSaving] = useState(false);
  const [configError, setConfigError] = useState('');

  const config = activeProject.config;
  const features = config.features;
  const enabledCount = Object.values(features).filter(Boolean).length;

  const applyConfigUpdate = async (patch, invalidateSandbox = false) => {
    setConfigError('');
    setIsSaving(true);
    try {
      await updateProjectConfig(activeProject.id, patch, invalidateSandbox);
    } catch (err) {
      setConfigError(err?.message || 'Failed to save configuration.');
    } finally {
      setIsSaving(false);
    }
  };

  const toggleFeature = (key) => {
    applyConfigUpdate(
      {
        features: {
          [key]: !features[key],
        },
      },
      true
    );
  };

  const selectAllFeatures = () => {
    applyConfigUpdate(
      {
        features: {
          apiClient: true,
          authSetup: true,
          usersUsage: true,
          errorHandling: true,
          pagination: true,
          logging: true,
        },
      },
      true
    );
  };

  const handleLanguageChange = (langId) => {
    if (langId === config.language) return;
    applyConfigUpdate({ language: langId }, true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Configure Integration"
        description={`Select code modules, target runtime, and rate-limit guardrails for ${
          activeProject.name || 'this application'
        }.`}
        badge={
          <StatusBadge
            status={enabledCount === 6 ? 'ready' : 'configured'}
            label={`${enabledCount}/6 Modules Enabled`}
          />
        }
        actions={
          <div className="flex items-center gap-3">
            {isSaving && (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-600" />
                Saving...
              </span>
            )}
            <Button variant="primary" size="md" onClick={() => navigate('/code')}>
              AI Code Generation
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />

      {configError && (
        <SecurityAlert tone="danger" title="Configuration Error" onDismiss={() => setConfigError('')}>
          {configError}
        </SecurityAlert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Capabilities Checkboxes */}
        <div className="lg:col-span-8 space-y-4">
          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Generated Integration Modules
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Check the components IntegrateAI should synthesize into your connector package.
                </p>
              </div>
              <button
                type="button"
                onClick={selectAllFeatures}
                className="text-xs font-semibold text-violet-700 hover:text-violet-600 cursor-pointer"
              >
                Enable All Recommended
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {MODULE_OPTIONS.map((mod) => {
                const Icon = mod.icon;
                const checked = Boolean(features[mod.key]);
                const targetFile = mod.fileMap[config.language] || mod.fileMap.python;

                return (
                  <label
                    key={mod.key}
                    className={`group relative flex cursor-pointer items-start gap-3.5 rounded-xl border p-4 transition ${
                      checked
                        ? 'border-violet-500 bg-violet-50/45 shadow-2xs ring-1 ring-violet-500/20'
                        : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/60'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleFeature(mod.key)}
                      className="mt-1 h-4 w-4 rounded border-slate-300 text-violet-700 focus:ring-violet-500 cursor-pointer accent-violet-700"
                    />
                    <div className="min-w-0 flex-1">
                      <span className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                        <Icon
                          className={`h-4 w-4 ${
                            checked ? 'text-violet-700' : 'text-slate-400'
                          }`}
                        />
                        {mod.title}
                      </span>
                      <p className="mt-1 text-xs text-slate-600 leading-relaxed">
                        {mod.description}
                      </p>
                      <span className="mt-2 inline-block rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                        {targetFile}
                      </span>
                    </div>
                  </label>
                );
              })}
            </div>
          </Card>

          <Card className="p-6">
            <h3 className="text-sm font-semibold text-slate-900 mb-4">
              Runtime Guardrails & Sync Policy
            </h3>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <SelectInput
                id="max-retries-select"
                label="Max Backoff Retries"
                value={config.maxRetries}
                onChange={(e) =>
                  applyConfigUpdate({
                    maxRetries: Number(e.target.value),
                  })
                }
              >
                {[2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>
                    {n} attempts
                  </option>
                ))}
              </SelectInput>

              <SelectInput
                id="page-size-select"
                label="Pagination Page Size"
                value={config.pageSize}
                onChange={(e) =>
                  applyConfigUpdate({
                    pageSize: Number(e.target.value),
                  })
                }
              >
                {[25, 50, 100, 200].map((n) => (
                  <option key={n} value={n}>
                    {n} records / page
                  </option>
                ))}
              </SelectInput>

              <SelectInput
                id="sync-interval-select"
                label="Sync Cadence"
                value={config.syncInterval}
                onChange={(e) =>
                  applyConfigUpdate({
                    syncInterval: e.target.value,
                  })
                }
              >
                <option value="Every 1 hour">Every 1 hour</option>
                <option value="Every 4 hours">Every 4 hours</option>
                <option value="Every 6 hours">Every 6 hours</option>
                <option value="Every 12 hours">Every 12 hours</option>
                <option value="Daily at 00:00 UTC">Daily at 00:00 UTC</option>
              </SelectInput>
            </div>
          </Card>
        </div>

        {/* Right Column: Language & AI Model */}
        <div className="lg:col-span-4 space-y-4">
          <Card className="p-6">
            <h2 className="text-base font-semibold text-slate-900 mb-1">
              Programming Language
            </h2>
            <p className="text-xs text-slate-500 mb-4">
              Defaults to Python; switch target runtime anytime.
            </p>

            <div className="space-y-2.5">
              {LANGUAGES.map((lang) => {
                const selected = config.language === lang.id;
                return (
                  <button
                    key={lang.id}
                    type="button"
                    onClick={() => handleLanguageChange(lang.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition cursor-pointer ${
                      selected
                        ? 'border-violet-600 bg-[#0A1022] text-white shadow-sm'
                        : 'border-slate-200 bg-slate-50/70 text-slate-800 hover:border-slate-300 hover:bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold">{lang.name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                            selected
                              ? 'bg-violet-500/30 text-violet-200'
                              : 'bg-slate-200 text-slate-600'
                          }`}
                        >
                          {lang.version}
                        </span>
                      </div>
                      {selected && <Check className="h-4 w-4 text-violet-400" />}
                    </div>
                    <p
                      className={`mt-1 text-xs ${
                        selected ? 'text-slate-300' : 'text-slate-500'
                      }`}
                    >
                      {lang.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </Card>

          <Card className="p-6">
            <div className="flex items-center gap-2 mb-1">
              <Cpu className="h-4 w-4 text-violet-600" />
              <h2 className="text-base font-semibold text-slate-900">AI Code Model</h2>
            </div>
            <p className="text-xs text-slate-500 mb-4">
              Select the foundation model used when a live provider API key is configured.
            </p>

            <div className="space-y-2.5">
              {AI_MODELS.map((model) => {
                const selected = config.aiModel === model.id;
                return (
                  <button
                    key={model.id}
                    type="button"
                    onClick={() => applyConfigUpdate({ aiModel: model.id })}
                    className={`w-full rounded-xl border p-3 text-left transition cursor-pointer ${
                      selected
                        ? 'border-violet-500 bg-violet-50/60 ring-1 ring-violet-500/20'
                        : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {model.name}
                      </span>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                        {model.provider}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500">{model.description}</p>
                  </button>
                );
              })}
            </div>

            <Button
              variant="primary"
              size="md"
              icon={Sparkles}
              onClick={() => navigate('/code')}
              className="mt-5 w-full"
            >
              Proceed to AI Code Generation
            </Button>
          </Card>
        </div>
      </div>
    </div>
  );
}

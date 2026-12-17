import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Link2,
  Sparkles,
  CheckCircle2,
  Loader2,
  ArrowRight,
  Globe,
  Shield,
  Gauge,
  ListTree,
  KeyRound,
  Search,
  X,
  ChevronDown,
  ChevronRight,
  XCircle,
  Table2,
  LayoutGrid,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { SAAS_PRESETS } from '../data/demoIntegrations';
import { validateDocsUrl } from '../utils/docAnalyzer';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import {
  Button,
  Card,
  EndpointCard,
  EndpointDetailsPanel,
  SecurityAlert,
  SelectInput,
  TextInput,
} from '../components/ui';

const ANALYSIS_STEPS = [
  {
    id: 'ssrf_validation',
    label: 'URL Validation & SSRF Guardrails',
    pendingHint: 'Checking HTTP(S) scheme, blocked internal hostnames, private IPs & DNS records...',
  },
  {
    id: 'public_fetch',
    label: 'Public Fetch & Redirect Revalidation',
    pendingHint: 'Fetching public specification with redirect hop SSRF checks & DNS revalidation...',
  },
  {
    id: 'spec_parse',
    label: 'OpenAPI JSON/YAML & HTML Parsing',
    pendingHint: 'Extracting endpoints, parameters, response schemas, pagination & rate limits...',
  },
  {
    id: 'schema_validation',
    label: 'AI Summarizer & Pydantic Schema Validation',
    pendingHint: 'Structuring contract and verifying strict Pydantic output schemas...',
  },
];

const METHOD_BADGE_STYLES = {
  GET: 'bg-violet-50 text-violet-700 ring-violet-200',
  POST: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  PUT: 'bg-amber-50 text-amber-700 ring-amber-200',
  PATCH: 'bg-sky-50 text-sky-700 ring-sky-200',
  DELETE: 'bg-rose-50 text-rose-700 ring-rose-200',
};

const SOURCE_LABELS = {
  demo_fixture_openapi_json: 'Demo Fixture (OpenAPI JSON)',
  demo_fixture_openapi_yaml: 'Demo Fixture (OpenAPI YAML)',
  demo_fixture_html: 'Demo Fixture (HTML + BeautifulSoup)',
  demo_fixture_seed: 'Demo Reference Contract',
  demo_fixture_offline: 'Offline Local Demo Fixture',
  openapi_json: 'Live OpenAPI JSON',
  openapi_yaml: 'Live OpenAPI YAML',
  openapi_linked_json: 'Linked OpenAPI JSON',
  openapi_linked_yaml: 'Linked OpenAPI YAML',
  html_beautifulsoup: 'Live HTML + BeautifulSoup',
  llm_openai: 'LLM Structured (OpenAI)',
  llm_anthropic: 'LLM Structured (Anthropic)',
  llm_gemini: 'LLM Structured (Gemini)',
};

export function ConnectAppPage() {
  const { activeProject, completeDocsAnalysis } = useIntegrations();
  const navigate = useNavigate();

  const [appName, setAppName] = useState(activeProject.name || '');
  const [docsUrl, setDocsUrl] = useState(activeProject.docsUrl || '');
  const [sourceMode, setSourceMode] = useState('auto');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [errorMsg, setErrorMsg] = useState('');
  const [analysisFailed, setAnalysisFailed] = useState(false);
  const [expandedEndpoint, setExpandedEndpoint] = useState(null);
  const [endpointSearch, setEndpointSearch] = useState('');
  const [methodFilter, setMethodFilter] = useState('ALL');
  const [endpointView, setEndpointView] = useState('table'); // table | cards

  useEffect(() => {
    setAppName(activeProject.name || '');
    setDocsUrl(activeProject.docsUrl || '');
    setErrorMsg('');
    setAnalysisFailed(false);
    setIsAnalyzing(false);
    setExpandedEndpoint(null);
    setEndpointSearch('');
    setMethodFilter('ALL');
  }, [activeProject.id]);

  const handleSelectPreset = (preset) => {
    setAppName(preset.name);
    setDocsUrl(preset.docsUrl);
    if (preset.name === 'Demo SaaS Fixture') {
      setSourceMode('demo');
    }
    setErrorMsg('');
    setAnalysisFailed(false);
  };

  const handleAnalyze = async (e) => {
    e.preventDefault();
    if (!appName.trim()) {
      setErrorMsg('Please enter an application name (e.g. Calendly).');
      setAnalysisFailed(true);
      return;
    }
    const urlCheck = validateDocsUrl(docsUrl);
    if (!urlCheck.valid) {
      setErrorMsg(urlCheck.reason);
      setAnalysisFailed(true);
      return;
    }

    setErrorMsg('');
    setAnalysisFailed(false);
    setIsAnalyzing(true);
    setStepIndex(0);
    setExpandedEndpoint(null);

    const t1 = setTimeout(() => setStepIndex(1), 240);
    const t2 = setTimeout(() => setStepIndex(2), 540);
    const t3 = setTimeout(() => setStepIndex(3), 860);

    try {
      await Promise.all([
        completeDocsAnalysis(activeProject.id, appName, docsUrl, sourceMode),
        new Promise((resolve) => setTimeout(resolve, 950)),
      ]);
      setStepIndex(4);
    } catch (err) {
      setAnalysisFailed(true);
      setErrorMsg(err?.message || 'Documentation analysis failed.');
    } finally {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      setIsAnalyzing(false);
    }
  };

  const analysisStatus = isAnalyzing
    ? 'analyzing'
    : analysisFailed
    ? 'failed'
    : activeProject.docsStatus === 'completed'
    ? 'completed'
    : 'idle';

  const spec = activeProject.docsSpec;
  const authMethods = spec?.authMethods || [];
  const allEndpoints = spec?.endpoints || [];

  const availableMethods = useMemo(() => {
    const counts = { ALL: allEndpoints.length };
    for (const ep of allEndpoints) {
      const m = (ep.method || 'GET').toUpperCase();
      counts[m] = (counts[m] || 0) + 1;
    }
    return counts;
  }, [allEndpoints]);

  const filteredEndpoints = useMemo(() => {
    const q = endpointSearch.trim().toLowerCase();
    return allEndpoints.filter((ep) => {
      const methodOk =
        methodFilter === 'ALL' || (ep.method || '').toUpperCase() === methodFilter;
      if (!methodOk) return false;
      if (!q) return true;

      const paramText = (ep.parameters || [])
        .map((p) => `${p.name} ${p.location} ${p.param_type} ${p.description || ''}`)
        .join(' ')
        .toLowerCase();
      const respText = (ep.response_schemas || [])
        .map((r) => `${r.status_code} ${(r.fields || []).join(' ')} ${r.description || ''}`)
        .join(' ')
        .toLowerCase();

      return (
        (ep.path || '').toLowerCase().includes(q) ||
        (ep.method || '').toLowerCase().includes(q) ||
        (ep.purpose || '').toLowerCase().includes(q) ||
        paramText.includes(q) ||
        respText.includes(q)
      );
    });
  }, [allEndpoints, endpointSearch, methodFilter]);

  const progressPercent = isAnalyzing
    ? Math.min(92, (stepIndex + 1) * 23)
    : analysisFailed
    ? Math.max(25, (stepIndex + 1) * 25)
    : activeProject.docsStatus === 'completed'
    ? 100
    : 0;

  const renderedSteps = useMemo(() => {
    const serverSteps = spec?.analysisSteps || [];
    return ANALYSIS_STEPS.map((base, idx) => {
      const matchedServer = serverSteps.find((s) => s.id === base.id);
      if (isAnalyzing) {
        if (stepIndex > idx) {
          return { ...base, state: 'passed', detail: base.pendingHint, durationMs: null };
        }
        if (stepIndex === idx) {
          return { ...base, state: 'running', detail: base.pendingHint, durationMs: null };
        }
        return { ...base, state: 'pending', detail: '', durationMs: null };
      }

      if (analysisFailed) {
        if (idx < stepIndex) {
          return { ...base, state: 'passed', detail: '', durationMs: null };
        }
        if (idx === stepIndex) {
          return { ...base, state: 'failed', detail: errorMsg, durationMs: null };
        }
        return { ...base, state: 'pending', detail: '', durationMs: null };
      }

      if (activeProject.docsStatus === 'completed') {
        if (matchedServer) {
          return {
            ...base,
            state: matchedServer.status || 'passed',
            detail: matchedServer.detail || '',
            durationMs: matchedServer.duration_ms ?? null,
          };
        }
        return { ...base, state: 'passed', detail: '', durationMs: null };
      }

      return { ...base, state: 'pending', detail: '', durationMs: null };
    });
  }, [spec, isAnalyzing, stepIndex, analysisFailed, errorMsg, activeProject.docsStatus]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Connect Application"
        description="Point IntegrateAI to a public OpenAPI JSON/YAML or HTML API documentation URL to verify network safety, extract endpoints & schemas, and store the contract for code generation."
        badge={<StatusBadge status={analysisStatus} label={`Analysis: ${analysisStatus}`} />}
        actions={
          activeProject.docsStatus === 'completed' && (
            <Button
              variant="primary"
              size="md"
              onClick={() => navigate('/configure')}
            >
              Configure Integration
              <ArrowRight className="h-4 w-4" />
            </Button>
          )
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Form & Progress Column */}
        <div className="lg:col-span-5 space-y-6">
          <Card className="p-6">
            <form onSubmit={handleAnalyze} className="space-y-5">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  Application & API Documentation
                </h2>
                <span className="text-xs font-mono text-slate-400">Step 01</span>
              </div>

              {/* Quick Presets */}
              <div>
                <p className="text-xs font-medium text-slate-500 mb-2">
                  Quick-fill SaaS docs or offline demo fixture:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {SAAS_PRESETS.map((preset) => (
                    <button
                      key={preset.name}
                      type="button"
                      onClick={() => handleSelectPreset(preset)}
                      className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition cursor-pointer ${
                        appName.toLowerCase() === preset.name.toLowerCase()
                          ? 'border-violet-500 bg-violet-50 text-violet-800 font-semibold'
                          : 'border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300 hover:bg-white'
                      }`}
                    >
                      {preset.name}
                    </button>
                  ))}
                </div>
              </div>

              <TextInput
                id="app-name-input"
                label="Application Name"
                type="text"
                value={appName}
                onChange={(e) => setAppName(e.target.value)}
                placeholder="e.g. Calendly, Petstore, Stripe"
              />

              <TextInput
                id="docs-url-input"
                label="API Documentation URL"
                type="url"
                icon={Link2}
                value={docsUrl}
                onChange={(e) => setDocsUrl(e.target.value)}
                placeholder="https://petstore3.swagger.io/api/v3/openapi.json"
                inputClassName="font-mono text-xs sm:text-sm"
                hint="Supports public OpenAPI JSON/YAML and HTML docs. SSRF blocks private IPs, localhost, DNS rebinding, and internal redirects."
              />

              <SelectInput
                id="source-mode-select"
                label="Analyzer Source Mode"
                value={sourceMode}
                onChange={(e) => setSourceMode(e.target.value)}
              >
                <option value="auto">Auto (Parse Live URL first, labelled Demo fallback if offline)</option>
                <option value="live">Live Fetch Only (Strict real OpenAPI JSON/YAML or HTML parse)</option>
                <option value="demo">Demo Fixture Mode (Offline verification without API key)</option>
              </SelectInput>

              {errorMsg && (
                <SecurityAlert tone="danger" title="Documentation Analysis Blocked / Unsupported">
                  {errorMsg}
                </SecurityAlert>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <Button
                  type="submit"
                  variant="navy"
                  size="md"
                  loading={isAnalyzing}
                  icon={Sparkles}
                >
                  {isAnalyzing ? 'Analyzing Documentation...' : 'Analyze Documentation'}
                </Button>

                {activeProject.docsStatus === 'completed' && !isAnalyzing && (
                  <button
                    type="button"
                    onClick={() => navigate('/configure')}
                    className="inline-flex items-center gap-1.5 text-sm font-semibold text-violet-700 hover:text-violet-600 transition cursor-pointer"
                  >
                    Next: Configure Modules
                    <ArrowRight className="h-4 w-4" />
                  </button>
                )}
              </div>
            </form>
          </Card>

          {/* Documentation Analysis Progress Panel */}
          <Card className="p-6">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Documentation Analysis Progress
                </h3>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  SSRF check · DNS revalidation · Redirect verification · Schema parse
                </p>
              </div>
              <StatusBadge status={analysisStatus} />
            </div>

            {/* Progress Bar */}
            <div className="mb-4">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500 mb-1.5">
                <span>
                  {isAnalyzing
                    ? `Running stage ${Math.min(4, stepIndex + 1)} of 4`
                    : analysisFailed
                    ? 'Stopped on security or parse validation error'
                    : activeProject.docsStatus === 'completed'
                    ? 'All extraction stages verified'
                    : 'Waiting for documentation URL'}
                </span>
                <span className="font-mono text-slate-700">{progressPercent}%</span>
              </div>
              <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${
                    analysisFailed
                      ? 'bg-rose-500'
                      : activeProject.docsStatus === 'completed' && !isAnalyzing
                      ? 'bg-emerald-500'
                      : 'bg-violet-600'
                  }`}
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
            </div>

            <div className="space-y-2.5">
              {renderedSteps.map((step) => {
                const isDone = step.state === 'passed';
                const isRunning = step.state === 'running';
                const isFail = step.state === 'failed';
                const isSkipped = step.state === 'skipped';

                return (
                  <div
                    key={step.id}
                    className={`rounded-xl border px-3.5 py-2.5 text-xs transition ${
                      isFail
                        ? 'border-rose-200 bg-rose-50/70 text-rose-950'
                        : isDone
                        ? 'border-emerald-200 bg-emerald-50/60 text-emerald-950'
                        : isRunning
                        ? 'border-violet-200 bg-violet-50/70 text-violet-950'
                        : isSkipped
                        ? 'border-amber-200 bg-amber-50/60 text-amber-950'
                        : 'border-slate-100 bg-slate-50 text-slate-500'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5 min-w-0">
                        {isFail ? (
                          <XCircle className="h-4 w-4 shrink-0 text-rose-600" />
                        ) : isDone ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                        ) : isRunning ? (
                          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-violet-600" />
                        ) : isSkipped ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-amber-600" />
                        ) : (
                          <span className="h-4 w-4 shrink-0 rounded-full border border-slate-300 bg-white" />
                        )}
                        <span className="font-semibold truncate">{step.label}</span>
                      </div>
                      {step.durationMs !== null && step.durationMs > 0 && (
                        <span className="font-mono text-[10px] text-slate-500 shrink-0">
                          {step.durationMs}ms
                        </span>
                      )}
                      {isSkipped && (
                        <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-800 shrink-0">
                          demo fallback
                        </span>
                      )}
                    </div>
                    {step.detail && (
                      <p className="mt-1 pl-6.5 text-[11px] opacity-85 leading-relaxed">
                        {step.detail}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          </Card>
        </div>

        {/* Right Extracted Spec Preview & Searchable Endpoints Table */}
        <div className="lg:col-span-7">
          <Card className="overflow-hidden h-full flex flex-col">
            <div className="border-b border-slate-800 bg-[#0A1022] px-6 py-4 text-white flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold">AI Extracted API Contract</h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {activeProject.analyzedAt
                    ? `Stored for code generation · Parsed at ${activeProject.analyzedAt}`
                    : 'Run Analyze Documentation to extract endpoints, auth schemes & rate limits'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {spec?.isDemoFallback && (
                  <span className="rounded-lg bg-amber-500/20 border border-amber-400/40 px-2.5 py-1 font-mono text-[11px] font-semibold text-amber-200">
                    Demo Fallback
                  </span>
                )}
                {spec?.specFormat && (
                  <span className="rounded-lg bg-slate-800 border border-slate-700 px-2.5 py-1 font-mono text-[11px] text-slate-200">
                    {spec.specFormat}
                  </span>
                )}
                {spec?.extractionSource && (
                  <span className="rounded-lg bg-slate-800 border border-slate-700 px-2.5 py-1 font-mono text-[11px] text-slate-200">
                    {SOURCE_LABELS[spec.extractionSource] || spec.extractionSource}
                  </span>
                )}
                {spec?.specConfidence && (
                  <span className="rounded-lg bg-violet-500/20 border border-violet-400/30 px-2.5 py-1 font-mono text-xs font-semibold text-violet-200">
                    {spec.specConfidence}
                  </span>
                )}
              </div>
            </div>

            {!spec || isAnalyzing ? (
              <div className="flex-1 flex flex-col items-center justify-center p-10 text-center min-h-[380px]">
                {isAnalyzing ? (
                  <>
                    <Loader2 className="h-8 w-8 animate-spin text-violet-600 mb-3" />
                    <p className="text-sm font-semibold text-slate-900">
                      Parsing {appName || 'API'} documentation schema...
                    </p>
                    <p className="text-xs text-slate-500 mt-1 max-w-xs">
                      Validating SSRF guardrails, revalidating DNS records, extracting OpenAPI/HTML definitions, and validating output.
                    </p>
                  </>
                ) : (
                  <>
                    <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-500 mb-3">
                      <ListTree className="h-6 w-6" />
                    </div>
                    <p className="text-sm font-semibold text-slate-900">
                      No API specification analyzed yet
                    </p>
                    <p className="text-xs text-slate-500 mt-1 max-w-sm">
                      Enter a public OpenAPI JSON/YAML or HTML docs URL and click Analyze Documentation.
                    </p>
                  </>
                )}
              </div>
            ) : (
              <div className="p-6 space-y-5 flex-1">
                {spec.isDemoFallback && (
                  <SecurityAlert tone="warning" title="Demo Fixture Mode Active (Not Live Parsed)">
                    {spec.fallbackReason ||
                      'Displaying clearly labelled Demo Fixture specification instead of live remote documentation.'}
                  </SecurityAlert>
                )}

                {spec.summary && (
                  <SecurityAlert tone="info" title="Extracted Contract Summary">
                    {spec.summary}
                  </SecurityAlert>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 mb-1">
                      <Globe className="h-3.5 w-3.5 text-violet-600" />
                      Base URL
                    </div>
                    <p className="font-mono text-xs font-semibold text-slate-900 break-all">
                      {spec.baseUrl}
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 mb-1">
                      <Shield className="h-3.5 w-3.5 text-violet-600" />
                      Authentication Detected
                    </div>
                    <p className="text-xs font-semibold text-slate-900">{spec.authMethod}</p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 mb-1">
                      <Gauge className="h-3.5 w-3.5 text-violet-600" />
                      Rate Limit Contract
                    </div>
                    <p className="text-xs font-semibold text-slate-900">{spec.rateLimit}</p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500 mb-1">
                      <ListTree className="h-3.5 w-3.5 text-violet-600" />
                      Pagination Pattern
                    </div>
                    <p className="text-xs font-semibold text-slate-900">{spec.paginationStyle}</p>
                  </div>
                </div>

                {/* Authentication Methods Details */}
                {authMethods.length > 0 && (
                  <div>
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                      Authentication Methods ({authMethods.length})
                    </h4>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                      {authMethods.map((auth) => (
                        <div
                          key={`${auth.name}-${auth.scheme_type}`}
                          className="rounded-xl border border-slate-200 bg-white p-3 text-xs space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="flex items-center gap-1.5 font-semibold text-slate-900">
                              <KeyRound className="h-3.5 w-3.5 text-violet-600" />
                              {auth.name}
                            </span>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                              {auth.scheme_type}
                            </span>
                          </div>
                          <p className="font-mono text-[11px] text-slate-600">{auth.location}</p>
                          {auth.scopes && auth.scopes.length > 0 && (
                            <div className="flex flex-wrap gap-1 pt-0.5">
                              {auth.scopes.map((scope) => (
                                <span
                                  key={scope}
                                  className="rounded bg-violet-50 px-1.5 py-0.5 font-mono text-[10px] text-violet-700"
                                >
                                  {scope}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Searchable Endpoints Table */}
                <div className="space-y-3 pt-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Extracted Endpoints ({filteredEndpoints.length} of {allEndpoints.length})
                      </h4>
                    </div>

                    <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
                      <button
                        type="button"
                        onClick={() => setEndpointView('table')}
                        className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition cursor-pointer ${
                          endpointView === 'table'
                            ? 'bg-white text-slate-900 shadow-xs'
                            : 'text-slate-500 hover:text-slate-800'
                        }`}
                      >
                        <Table2 className="h-3.5 w-3.5" />
                        Table
                      </button>
                      <button
                        type="button"
                        onClick={() => setEndpointView('cards')}
                        className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition cursor-pointer ${
                          endpointView === 'cards'
                            ? 'bg-white text-slate-900 shadow-xs'
                            : 'text-slate-500 hover:text-slate-800'
                        }`}
                      >
                        <LayoutGrid className="h-3.5 w-3.5" />
                        Cards
                      </button>
                    </div>
                  </div>

                  {/* Search Input + Method Filter Bar */}
                  <div className="flex flex-col sm:flex-row gap-2.5 sm:items-center justify-between">
                    <div className="relative flex-1">
                      <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
                      <input
                        id="endpoint-search-input"
                        type="text"
                        value={endpointSearch}
                        onChange={(e) => setEndpointSearch(e.target.value)}
                        placeholder="Search endpoints by path, purpose, parameter, or response field..."
                        aria-label="Search extracted API endpoints"
                        className="w-full rounded-xl border border-slate-200 bg-white pl-9 pr-8 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-violet-500 focus:outline-none focus:ring-2 focus:ring-violet-500/15"
                      />
                      {endpointSearch && (
                        <button
                          type="button"
                          onClick={() => setEndpointSearch('')}
                          aria-label="Clear endpoint search"
                          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>

                    <div className="flex flex-wrap gap-1">
                      {Object.keys(availableMethods).map((methodKey) => (
                        <button
                          key={methodKey}
                          type="button"
                          onClick={() => setMethodFilter(methodKey)}
                          className={`rounded-lg px-2.5 py-1.5 font-mono text-[11px] font-semibold transition cursor-pointer ${
                            methodFilter === methodKey
                              ? 'bg-[#0A1022] text-white'
                              : 'bg-slate-100 text-slate-600 hover:bg-slate-200/70'
                          }`}
                        >
                          {methodKey} ({availableMethods[methodKey]})
                        </button>
                      ))}
                    </div>
                  </div>

                  {filteredEndpoints.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center">
                      <p className="text-xs font-medium text-slate-700">
                        No extracted endpoints match &ldquo;{endpointSearch || methodFilter}&rdquo;.
                      </p>
                      <button
                        type="button"
                        onClick={() => {
                          setEndpointSearch('');
                          setMethodFilter('ALL');
                        }}
                        className="mt-2 text-xs font-semibold text-violet-700 hover:text-violet-600 cursor-pointer"
                      >
                        Clear search & filters
                      </button>
                    </div>
                  ) : endpointView === 'table' ? (
                    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
                      <table
                        aria-label="Extracted API Endpoints Table"
                        className="min-w-full divide-y divide-slate-200 text-xs"
                      >
                        <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                          <tr>
                            <th scope="col" className="px-3.5 py-2.5 text-left">
                              Method
                            </th>
                            <th scope="col" className="px-3.5 py-2.5 text-left">
                              Endpoint Path
                            </th>
                            <th scope="col" className="px-3.5 py-2.5 text-left hidden md:table-cell">
                              Purpose
                            </th>
                            <th scope="col" className="px-3.5 py-2.5 text-left">
                              Params
                            </th>
                            <th scope="col" className="px-3.5 py-2.5 text-left">
                              Responses
                            </th>
                            <th scope="col" className="px-3 py-2.5 text-right">
                              Schema
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {filteredEndpoints.map((ep, idx) => {
                            const key = `${ep.method}-${ep.path}-${idx}`;
                            const params = ep.parameters || [];
                            const resps = ep.response_schemas || [];
                            const hasDetails = params.length > 0 || resps.length > 0;
                            const isOpen = expandedEndpoint === key;
                            const methodStyle =
                              METHOD_BADGE_STYLES[ep.method] ||
                              'bg-slate-100 text-slate-700 ring-slate-200';

                            return (
                              <React.Fragment key={key}>
                                <tr
                                  onClick={() =>
                                    hasDetails && setExpandedEndpoint(isOpen ? null : key)
                                  }
                                  className={`transition ${
                                    hasDetails ? 'cursor-pointer hover:bg-slate-50/80' : ''
                                  } ${isOpen ? 'bg-violet-50/40' : ''}`}
                                >
                                  <td className="px-3.5 py-2.5 whitespace-nowrap">
                                    <span
                                      className={`inline-block rounded-md px-2 py-0.5 font-mono text-[10px] font-bold ring-1 ring-inset ${methodStyle}`}
                                    >
                                      {ep.method}
                                    </span>
                                  </td>
                                  <td className="px-3.5 py-2.5 font-mono font-semibold text-slate-900">
                                    <div>{ep.path}</div>
                                    <div className="md:hidden font-sans font-normal text-[11px] text-slate-500 mt-0.5">
                                      {ep.purpose}
                                    </div>
                                  </td>
                                  <td className="px-3.5 py-2.5 text-slate-600 hidden md:table-cell max-w-[220px]">
                                    <span className="line-clamp-2">{ep.purpose}</span>
                                  </td>
                                  <td className="px-3.5 py-2.5 whitespace-nowrap font-mono text-[11px] text-slate-600">
                                    {params.length > 0 ? (
                                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-700">
                                        {params.length}
                                      </span>
                                    ) : (
                                      <span className="text-slate-400">0</span>
                                    )}
                                  </td>
                                  <td className="px-3.5 py-2.5 whitespace-nowrap">
                                    <div className="flex flex-wrap gap-1">
                                      {resps.length > 0 ? (
                                        resps.slice(0, 3).map((r, rIdx) => (
                                          <span
                                            key={`${r.status_code}-${rIdx}`}
                                            className="rounded bg-emerald-50 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200"
                                          >
                                            {r.status_code}
                                          </span>
                                        ))
                                      ) : (
                                        <span className="text-slate-400 font-mono text-[10px]">
                                          —
                                        </span>
                                      )}
                                    </div>
                                  </td>
                                  <td className="px-3.5 py-2.5 text-right whitespace-nowrap">
                                    {hasDetails ? (
                                      <button
                                        type="button"
                                        aria-label={`Inspect schema for ${ep.method} ${ep.path}`}
                                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-violet-700 hover:text-violet-600 cursor-pointer"
                                      >
                                        {isOpen ? (
                                          <>
                                            Hide
                                            <ChevronDown className="h-3.5 w-3.5" />
                                          </>
                                        ) : (
                                          <>
                                            Inspect
                                            <ChevronRight className="h-3.5 w-3.5" />
                                          </>
                                        )}
                                      </button>
                                    ) : (
                                      <span className="text-[11px] text-slate-400">—</span>
                                    )}
                                  </td>
                                </tr>

                                {isOpen && hasDetails && (
                                  <tr className="bg-slate-50/90">
                                    <td colSpan={6} className="px-4 py-3.5">
                                      <EndpointDetailsPanel endpoint={ep} />
                                    </td>
                                  </tr>
                                )}
                              </React.Fragment>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {filteredEndpoints.map((ep, idx) => {
                        const key = `${ep.method}-${ep.path}-${idx}`;
                        return (
                          <EndpointCard
                            key={key}
                            endpoint={ep}
                            expanded={expandedEndpoint === key}
                            onToggle={() =>
                              setExpandedEndpoint(expandedEndpoint === key ? null : key)
                            }
                          />
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

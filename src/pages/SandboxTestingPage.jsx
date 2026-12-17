import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Play,
  CheckCircle2,
  XCircle,
  Clock,
  Loader2,
  Terminal,
  ArrowRight,
  ShieldAlert,
  RotateCw,
  ShieldCheck,
  AlertTriangle,
  History,
  Wrench,
  Ban,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SecurityAlert, SelectInput } from '../components/ui';

export function SandboxTestingPage() {
  const {
    activeProject,
    backendStatus,
    sandboxStatusInfo,
    refreshSandboxStatus,
    executeBackendSandboxTests,
    recordSandboxResults,
  } = useIntegrations();
  const navigate = useNavigate();

  const [tests, setTests] = useState(activeProject.sandbox?.tests || []);
  const [logs, setLogs] = useState(activeProject.sandbox?.logs || []);
  const [auditLogs, setAuditLogs] = useState(activeProject.sandbox?.auditLogs || []);
  const [sandboxStatus, setSandboxStatus] = useState(
    activeProject.sandbox?.sandboxStatus || 'ready'
  );
  const [unavailableReason, setUnavailableReason] = useState(
    activeProject.sandbox?.unavailableReason || null
  );
  const [isRunning, setIsRunning] = useState(false);
  const [sandboxError, setSandboxError] = useState('');
  const [scenario, setScenario] = useState('standard');
  const [selectedTestId, setSelectedTestId] = useState('auth');

  useEffect(() => {
    setTests(activeProject.sandbox?.tests || []);
    setLogs(activeProject.sandbox?.logs || []);
    setAuditLogs(activeProject.sandbox?.auditLogs || []);
    setSandboxStatus(activeProject.sandbox?.sandboxStatus || 'ready');
    setUnavailableReason(activeProject.sandbox?.unavailableReason || null);
    setIsRunning(false);
  }, [activeProject.id, activeProject.sandbox]);

  useEffect(() => {
    if (backendStatus === 'connected') {
      refreshSandboxStatus();
    }
  }, [backendStatus, refreshSandboxStatus]);

  const passedCount = tests.filter((t) => t.status === 'passed').length;
  const failedCount = tests.filter((t) => t.status === 'failed').length;
  const blockedCount = tests.filter((t) => t.status === 'blocked').length;
  const unavailableCount = tests.filter((t) => t.status === 'unavailable').length;
  const totalDurationMs = tests.reduce((sum, t) => sum + (t.durationMs || 0), 0);

  const dockerUnavailable =
    backendStatus !== 'connected' ||
    (sandboxStatusInfo && (!sandboxStatusInfo.docker_available || !sandboxStatusInfo.image_ready)) ||
    sandboxStatus === 'unavailable';

  const allPassed =
    sandboxStatus !== 'unavailable' &&
    sandboxStatus !== 'security_blocked' &&
    tests.length > 0 &&
    passedCount === tests.length;

  const selectedTest = tests.find((t) => t.id === selectedTestId) || tests[0];

  const applyOfflineUnavailableState = (reasonText) => {
    const blockedTests = tests.map((t) => ({
      ...t,
      status: 'unavailable',
      durationMs: null,
      summary: `Sandbox unavailable: ${reasonText}`,
      trace: 'HOST_EXECUTION_REFUSED — Isolated Docker container required',
    }));
    const nextLogs = [
      `[AUDIT] SANDBOX_UNAVAILABLE: ${reasonText}`,
      '[AUDIT] Host execution is strictly disabled. Deployment remains locked.',
    ];
    setTests(blockedTests);
    setLogs(nextLogs);
    setSandboxStatus('unavailable');
    setUnavailableReason(reasonText);
    recordSandboxResults(activeProject.id, blockedTests, nextLogs);
  };

  const runAllTests = async () => {
    if (isRunning) return;
    setSandboxError('');
    setIsRunning(true);

    if (backendStatus !== 'connected') {
      applyOfflineUnavailableState(
        'Backend API / Docker Sandbox is offline. Start FastAPI and Docker to run isolated container tests.'
      );
      setIsRunning(false);
      return;
    }

    setTests((prev) =>
      prev.map((t) => ({ ...t, status: 'running', durationMs: null }))
    );

    try {
      const res = await executeBackendSandboxTests(activeProject.id, scenario);
      if (!res) {
        applyOfflineUnavailableState('Backend API unreachable. Host execution refused.');
        return;
      }

      setTests(res.integration.sandbox.tests);
      setLogs(res.integration.sandbox.logs);
      setAuditLogs(res.integration.sandbox.auditLogs || []);
      setSandboxStatus(res.sandboxStatus);
      setUnavailableReason(res.unavailableReason);
    } catch (err) {
      setSandboxError(err?.message || 'Sandbox verification request failed.');
      setTests(activeProject.sandbox?.tests || []);
    } finally {
      setIsRunning(false);
    }
  };

  const runSingleTest = async (testId) => {
    if (isRunning) return;
    setSandboxError('');
    setIsRunning(true);
    setSelectedTestId(testId);

    if (backendStatus !== 'connected') {
      applyOfflineUnavailableState(
        'Backend API / Docker Sandbox is offline. Host execution refused.'
      );
      setIsRunning(false);
      return;
    }

    setTests((prev) =>
      prev.map((t) => (t.id === testId ? { ...t, status: 'running' } : t))
    );

    try {
      const res = await executeBackendSandboxTests(activeProject.id, scenario, testId);
      if (!res) {
        applyOfflineUnavailableState('Backend API unreachable. Host execution refused.');
        return;
      }

      setTests(res.integration.sandbox.tests);
      setLogs(res.integration.sandbox.logs);
      setAuditLogs(res.integration.sandbox.auditLogs || []);
      setSandboxStatus(res.sandboxStatus);
      setUnavailableReason(res.unavailableReason);
    } catch (err) {
      setSandboxError(err?.message || 'Single sandbox test failed.');
      setTests(activeProject.sandbox?.tests || []);
    } finally {
      setIsRunning(false);
    }
  };

  const limits = sandboxStatusInfo?.limits || {
    image: 'integrateai-sandbox:latest',
    cpus: '0.5',
    memory: '256m',
    pids_limit: '64',
    timeout_seconds: 20,
    network: 'none',
    host_mounts: 'disabled',
  };

  const headerStatus =
    sandboxStatus === 'security_blocked' || blockedCount > 0
      ? 'blocked'
      : sandboxStatus === 'unavailable' || unavailableCount > 0
      ? 'unavailable'
      : allPassed
      ? 'passed'
      : failedCount > 0
      ? 'failed'
      : 'pending';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Sandbox Testing"
        description={`Execute pre-scanned ${
          activeProject.name || 'SaaS'
        } code across 9 suites inside an ephemeral, network-isolated Docker container using mock API responses.`}
        badge={
          <StatusBadge
            status={headerStatus}
            label={
              headerStatus === 'blocked'
                ? 'Blocked by Security Scan'
                : headerStatus === 'unavailable'
                ? 'Sandbox Unavailable'
                : `${passedCount}/${tests.length} Passed`
            }
          />
        }
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            {(failedCount > 0 || blockedCount > 0) && (
              <Button variant="outline" size="sm" icon={Wrench} onClick={() => navigate('/debug')}>
                Open AI Debug &amp; Fix
              </Button>
            )}
            <Button
              variant="navy"
              size="md"
              icon={Play}
              loading={isRunning}
              onClick={runAllTests}
            >
              {isRunning ? 'Running All Tests...' : 'Run All Tests'}
            </Button>

            <Button variant="primary" size="md" onClick={() => navigate('/deploy')}>
              Production Approval
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />

      {sandboxError && (
        <SecurityAlert
          tone="danger"
          title="Sandbox Execution Error"
          onDismiss={() => setSandboxError('')}
        >
          {sandboxError}
        </SecurityAlert>
      )}

      {/* Security Warning / Docker Isolation Banner */}
      {dockerUnavailable ? (
        <SecurityAlert
          tone="warning"
          title="Sandbox Unavailable — Isolated Docker Container Required"
          action={
            <Button variant="outline" size="xs" icon={RotateCw} onClick={refreshSandboxStatus}>
              Recheck Docker
            </Button>
          }
        >
          <p>
            {unavailableReason ||
              sandboxStatusInfo?.reason ||
              (backendStatus !== 'connected'
                ? 'Backend API is offline. Start FastAPI and Docker to run isolated container tests.'
                : 'Docker is unavailable on this host. Host execution is disabled for security.')}
          </p>
          <p className="mt-1 font-mono text-[11px] text-amber-800">
            Build image once Docker is running: docker build -t {limits.image} ./backend/sandbox
          </p>
        </SecurityAlert>
      ) : (
        <SecurityAlert
          tone="success"
          title={`Docker Container Isolation Ready (v${sandboxStatusInfo?.docker_version})`}
          action={<StatusBadge status="ready" label="Container Ready" />}
        >
          <span className="font-mono text-[11px]">
            --network={limits.network} · --read-only · --cpus={limits.cpus} · --memory={limits.memory} · host mounts {limits.host_mounts}
          </span>
        </SecurityAlert>
      )}

      {/* Sandbox Results Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Passed Suites
          </span>
          <p className="mt-1 text-2xl font-bold text-emerald-600 tabular-nums">
            {passedCount}/{tests.length}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Failed
          </span>
          <p className="mt-1 text-2xl font-bold text-rose-600 tabular-nums">{failedCount}</p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Blocked / Unavailable
          </span>
          <p className="mt-1 text-2xl font-bold text-amber-600 tabular-nums">
            {blockedCount + unavailableCount}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Total Runtime
          </span>
          <p className="mt-1 text-2xl font-bold text-slate-900 font-mono tabular-nums">
            {totalDurationMs > 0 ? `${totalDurationMs}ms` : '—'}
          </p>
        </Card>
      </div>

      {/* Sandbox Safeguard Controls */}
      <Card className="p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-700">
            <ShieldAlert className="h-4 w-4" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">
              Mock Fixture & Fault-Injection Profile
            </p>
            <p className="text-xs text-slate-500">
              Uses synthetic sandbox credentials and mock HTTP responses—never real production secrets.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 min-w-[260px]">
          <SelectInput
            id="sandbox-scenario"
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            disabled={isRunning}
            className="w-full"
          >
            <option value="standard">Standard Mock Verification (Pass All 9)</option>
            <option value="auth_failure">Simulate Expired OAuth Token (401)</option>
            <option value="rate_limit_failure">Simulate Sustained Rate Limit (429)</option>
            <option value="timeout_failure">Simulate Upstream Read Timeout</option>
          </SelectInput>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Individual Test Result Panels */}
        <div className="lg:col-span-7 space-y-3">
          {tests.map((test) => {
            const isSelected = test.id === selectedTest?.id;
            return (
              <Card
                key={test.id}
                onClick={() => setSelectedTestId(test.id)}
                className={`p-4 transition cursor-pointer ${
                  isSelected
                    ? 'border-violet-500 ring-2 ring-violet-500/15'
                    : 'hover:border-slate-300'
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="mt-0.5 shrink-0">
                      {test.status === 'passed' ? (
                        <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                      ) : test.status === 'failed' ? (
                        <XCircle className="h-5 w-5 text-rose-600" />
                      ) : test.status === 'blocked' ? (
                        <Ban className="h-5 w-5 text-rose-600" />
                      ) : test.status === 'unavailable' ? (
                        <AlertTriangle className="h-5 w-5 text-amber-500" />
                      ) : test.status === 'running' ? (
                        <Loader2 className="h-5 w-5 animate-spin text-violet-600" />
                      ) : (
                        <Clock className="h-5 w-5 text-slate-400" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-slate-900">
                          {test.name}
                        </h3>
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                          {test.category}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">{test.summary}</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2.5 shrink-0">
                    {test.durationMs !== null && (
                      <span className="font-mono text-xs tabular-nums text-slate-500">
                        {test.durationMs}ms
                      </span>
                    )}
                    <StatusBadge status={test.status} />
                    <button
                      type="button"
                      disabled={isRunning}
                      onClick={(e) => {
                        e.stopPropagation();
                        runSingleTest(test.id);
                      }}
                      title={`Run ${test.name}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 disabled:opacity-40 cursor-pointer"
                    >
                      <RotateCw className="h-3 w-3" />
                      <span className="hidden sm:inline">Run Test</span>
                    </button>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>

        {/* Right Column: Trace Inspector + Console + Audit Trail */}
        <div className="lg:col-span-5 space-y-4">
          <Card className="p-5">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Assertion & Mock Trace
              </span>
              {selectedTest && <StatusBadge status={selectedTest.status} />}
            </div>
            <p className="text-sm font-semibold text-slate-900">{selectedTest?.name}</p>
            <p className="mt-1 text-xs text-slate-600">{selectedTest?.summary}</p>
            <div className="mt-3 rounded-xl bg-[#0A1022] p-3 font-mono text-xs text-violet-300 overflow-x-auto">
              {selectedTest?.trace || 'No trace captured yet.'}
            </div>
          </Card>

          <div className="rounded-2xl border border-slate-800 bg-[#0A1022] text-slate-200 shadow-md overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <div className="flex items-center gap-2">
                <Terminal className="h-4 w-4 text-violet-400" />
                <span className="text-xs font-semibold text-white">
                  Sandbox Execution Log (Redacted)
                </span>
              </div>
              <span className="font-mono text-[11px] text-slate-400">
                {activeProject.sandbox?.lastRunAt || 'Idle'}
              </span>
            </div>
            <div className="p-4 font-mono text-xs space-y-1.5 max-h-[240px] overflow-y-auto scrollbar-dark leading-relaxed">
              {logs.map((line, i) => {
                const isFail = line.includes('[FAIL]') || line.includes('BLOCKED');
                const isPass = line.includes('[PASS]') || line.includes('PASSED');
                const isWarn = line.includes('WARN') || line.includes('UNAVAILABLE');
                return (
                  <div
                    key={`${i}-${line.slice(0, 12)}`}
                    className={
                      isFail
                        ? 'text-rose-400'
                        : isPass
                        ? 'text-emerald-400'
                        : isWarn
                        ? 'text-amber-300'
                        : 'text-slate-300'
                    }
                  >
                    {line}
                  </div>
                );
              })}
            </div>
          </div>

          <Card className="p-5">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-violet-600" />
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                  Security & Audit Trail
                </h3>
              </div>
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
            </div>
            {auditLogs.length === 0 ? (
              <p className="text-xs text-slate-500">
                No sandbox audit events recorded yet.
              </p>
            ) : (
              <div className="space-y-2 max-h-[200px] overflow-y-auto">
                {auditLogs.map((entry, idx) => (
                  <div
                    key={entry.id || `${entry.event_type}-${idx}`}
                    className="rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-800 text-[11px]">
                        {entry.event_type}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {entry.created_at}
                      </span>
                    </div>
                    <p className="mt-0.5 text-slate-600">{entry.summary}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

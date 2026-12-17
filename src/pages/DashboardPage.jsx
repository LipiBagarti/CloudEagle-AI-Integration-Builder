import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus,
  Layers,
  CheckCircle2,
  AlertTriangle,
  Users,
  Search,
  Code2,
  FlaskConical,
  Rocket,
  ArrowUpRight,
  ExternalLink,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { AI_MODELS } from '../data/demoIntegrations';
import { Button, Card, Modal, SecurityAlert } from '../components/ui';

export function DashboardPage() {
  const {
    integrations,
    backendStatus,
    apiError,
    clearApiError,
    syncWithBackend,
    setActiveProject,
    createNewIntegration,
  } = useIntegrations();
  const navigate = useNavigate();

  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [inspectingFailed, setInspectingFailed] = useState(null);

  const stats = useMemo(() => {
    const total = integrations.length;
    const successful = integrations.filter((i) => i.status === 'deployed').length;
    const failed = integrations.filter((i) => i.status === 'failed').length;
    const inPipeline = integrations.filter(
      (i) => i.status === 'sandbox_passed' || i.status === 'configured' || i.status === 'draft'
    ).length;
    const totalUsers = integrations.reduce((sum, i) => sum + (i.usersSynced || 0), 0);
    return { total, successful, failed, inPipeline, totalUsers };
  }, [integrations]);

  const filteredProjects = useMemo(() => {
    return integrations.filter((item) => {
      const matchesSearch =
        !searchQuery.trim() ||
        (item.name || 'Untitled').toLowerCase().includes(searchQuery.toLowerCase()) ||
        (item.category || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
        (item.config?.language || '').toLowerCase().includes(searchQuery.toLowerCase());

      const matchesFilter =
        statusFilter === 'all' ||
        (statusFilter === 'deployed' && item.status === 'deployed') ||
        (statusFilter === 'failed' && item.status === 'failed') ||
        (statusFilter === 'pipeline' &&
          ['sandbox_passed', 'configured', 'draft'].includes(item.status));

      return matchesSearch && matchesFilter;
    });
  }, [integrations, searchQuery, statusFilter]);

  const failedIntegrations = integrations.filter((i) => i.status === 'failed');
  const calendlyProject =
    integrations.find((i) => i.id === 'int-calendly') || integrations[0];

  const handleCreateNew = () => {
    createNewIntegration();
    navigate('/connect');
  };

  const handleOpenProject = (project, targetRoute) => {
    setActiveProject(project.id);
    if (targetRoute) {
      navigate(targetRoute);
      return;
    }
    if (project.status === 'draft') navigate('/connect');
    else if (project.status === 'failed') navigate('/sandbox');
    else if (project.status === 'sandbox_passed') navigate('/deploy');
    else navigate('/code');
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Build, verify, and deploy AI-generated SaaS connectors with isolated sandbox guardrails and human approval."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="outline"
              size="sm"
              icon={RefreshCw}
              loading={backendStatus === 'checking'}
              onClick={syncWithBackend}
            >
              {backendStatus === 'checking' ? 'Syncing...' : 'Refresh'}
            </Button>
            <Button variant="primary" size="md" icon={Plus} onClick={handleCreateNew}>
              Create New Integration
            </Button>
          </div>
        }
      />

      {apiError && (
        <SecurityAlert tone="danger" title="API Synchronization Error" onDismiss={clearApiError}>
          {apiError}
        </SecurityAlert>
      )}

      {/* KPI Metrics Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Total Integrations
            </span>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0A1022] text-white">
              <Layers className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
              {stats.total}
            </span>
            <span className="text-xs font-semibold text-violet-700">
              {stats.inPipeline} in build pipeline
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Connectors across Python, TypeScript & Go
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Successful Integrations
            </span>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 ring-1 ring-emerald-200">
              <CheckCircle2 className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
              {stats.successful}
            </span>
            <span className="text-xs font-semibold text-emerald-600 tabular-nums">
              {stats.total > 0 ? Math.round((stats.successful / stats.total) * 100) : 0}% live rate
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Verified in sandbox and approved for prod sync
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Failed Integrations
            </span>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-rose-50 text-rose-600 ring-1 ring-rose-200">
              <AlertTriangle className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
              {stats.failed}
            </span>
            <span className="text-xs font-semibold text-rose-600">
              {stats.failed > 0 ? 'Requires remediation' : 'All healthy'}
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Production deploy locked on failed checks
          </p>
        </Card>

        <Card variant="navy" className="p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Synced SaaS Seats
            </span>
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-500/20 text-violet-300 ring-1 ring-violet-400/30">
              <Users className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-3 flex items-baseline gap-2.5">
            <span className="text-3xl font-bold tracking-tight text-white tabular-nums">
              {stats.totalUsers.toLocaleString()}
            </span>
            <span className="text-xs font-medium text-violet-300">Active telemetry</span>
          </div>
          <p className="mt-1.5 text-xs text-slate-400">
            Provisioned seats & usage metrics synced
          </p>
        </Card>
      </div>

      {/* Highlighted Calendly Example Pipeline Card */}
      {calendlyProject && (
        <Card className="p-5 bg-gradient-to-r from-white via-white to-violet-50/40">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-start gap-3.5">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#0A1022] text-sm font-bold text-white shadow-xs">
                CA
              </div>
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-violet-800">
                    <Sparkles className="h-3 w-3" />
                    Reference Example
                  </span>
                  <h2 className="text-sm font-semibold text-slate-900">
                    {calendlyProject.name} Integration ({calendlyProject.codeGeneration?.version || 'v1.2'})
                  </h2>
                  <StatusBadge status={calendlyProject.status} />
                </div>
                <p className="text-xs text-slate-600">
                  Docs:{' '}
                  <span className="font-mono text-[11px] text-slate-700">
                    {calendlyProject.docsUrl}
                  </span>{' '}
                  · {calendlyProject.docsSpec?.endpoints?.length || 4} endpoints ·{' '}
                  {calendlyProject.usersSynced} users synced
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                icon={Code2}
                onClick={() => handleOpenProject(calendlyProject, '/code')}
              >
                Inspect Code
              </Button>
              <Button
                variant="outline"
                size="sm"
                icon={FlaskConical}
                onClick={() => handleOpenProject(calendlyProject, '/sandbox')}
              >
                Sandbox Tests
              </Button>
              <Button
                variant="primary"
                size="sm"
                icon={Rocket}
                onClick={() => handleOpenProject(calendlyProject, '/deploy')}
              >
                Deployment Approval
              </Button>
            </div>
          </div>
        </Card>
      )}

      {/* Attention Banner for Failed Integrations */}
      {failedIntegrations.length > 0 && (
        <SecurityAlert
          tone="danger"
          title={`${failedIntegrations[0].name} failed sandbox authentication verification`}
          action={
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="xs"
                onClick={() => setInspectingFailed(failedIntegrations[0])}
              >
                Quick Diagnostics
              </Button>
              <Button
                variant="danger"
                size="xs"
                icon={ArrowUpRight}
                onClick={() => handleOpenProject(failedIntegrations[0], '/sandbox')}
              >
                Open Sandbox
              </Button>
            </div>
          }
        >
          {failedIntegrations[0].failureReason ||
            'One or more sandbox checks failed. Production deployment is safeguarded until resolved.'}
        </SecurityAlert>
      )}

      {/* Recent Projects Table */}
      <Card className="overflow-hidden">
        <div className="flex flex-col gap-3 border-b border-slate-200 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Recent Projects</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Select any integration to analyze docs, inspect generated Python code, or review deployment readiness.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex rounded-xl bg-slate-100 p-1 text-xs font-medium">
              {[
                { id: 'all', label: 'All' },
                { id: 'deployed', label: 'Deployed' },
                { id: 'pipeline', label: 'In Pipeline' },
                { id: 'failed', label: 'Failed' },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStatusFilter(tab.id)}
                  className={`rounded-lg px-2.5 py-1 transition cursor-pointer ${
                    statusFilter === tab.id
                      ? 'bg-white text-slate-900 shadow-2xs font-semibold'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search apps..."
                className="w-44 sm:w-52 rounded-xl border border-slate-200 bg-slate-50 pl-8 pr-3 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-violet-500 focus:bg-white focus:outline-none focus:ring-4 focus:ring-violet-500/10"
              />
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 pl-6 pr-3">Application</th>
                <th className="px-3 py-3">Language & AI Model</th>
                <th className="px-3 py-3">Sandbox Checks</th>
                <th className="px-3 py-3">Users Synced</th>
                <th className="px-3 py-3">Status</th>
                <th className="py-3 pl-3 pr-6 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {filteredProjects.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-6 py-10 text-center text-sm text-slate-500">
                    No integration projects match your filter.
                  </td>
                </tr>
              ) : (
                filteredProjects.map((project) => {
                  const passedCount =
                    project.sandbox?.tests?.filter((t) => t.status === 'passed').length || 0;
                  const totalTests = project.sandbox?.tests?.length || 9;
                  const modelName =
                    AI_MODELS.find((m) => m.id === project.config?.aiModel)?.name || 'Claude 3.5 Sonnet';

                  return (
                    <tr key={project.id} className="group hover:bg-slate-50/80 transition">
                      <td className="py-3.5 pl-6 pr-3">
                        <div className="flex items-center gap-3">
                          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#0A1022] text-xs font-bold text-white">
                            {(project.name || 'U').slice(0, 2).toUpperCase()}
                          </div>
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() => handleOpenProject(project)}
                              className="font-semibold text-slate-900 hover:text-violet-700 transition text-left cursor-pointer flex items-center gap-1"
                            >
                              <span className="truncate">{project.name || 'Untitled Integration'}</span>
                            </button>
                            <div className="flex items-center gap-2 text-xs text-slate-500">
                              <span>{project.category || 'SaaS'}</span>
                              <span>·</span>
                              <span className="truncate max-w-[200px]">{project.lastRun}</span>
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="px-3 py-3.5">
                        <div className="flex flex-col">
                          <span className="text-xs font-semibold text-slate-800 capitalize">
                            {project.config?.language || 'python'}{' '}
                            <span className="font-mono text-[11px] font-normal text-slate-500">
                              {project.codeGeneration?.version || 'v1.0'}
                            </span>
                          </span>
                          <span className="text-xs text-slate-500">{modelName}</span>
                        </div>
                      </td>

                      <td className="px-3 py-3.5">
                        <div className="flex items-center gap-2">
                          <div className="w-20 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                project.status === 'failed'
                                  ? 'bg-rose-500'
                                  : passedCount === totalTests
                                  ? 'bg-emerald-500'
                                  : 'bg-violet-500'
                              }`}
                              style={{ width: `${(passedCount / totalTests) * 100}%` }}
                            />
                          </div>
                          <span className="text-xs font-mono tabular-nums text-slate-600">
                            {passedCount}/{totalTests}
                          </span>
                        </div>
                      </td>

                      <td className="px-3 py-3.5 font-mono text-xs tabular-nums text-slate-700">
                        {project.usersSynced > 0 ? project.usersSynced.toLocaleString() : '—'}
                      </td>

                      <td className="px-3 py-3.5">
                        <StatusBadge status={project.status} />
                      </td>

                      <td className="py-3.5 pl-3 pr-6 text-right">
                        <div className="inline-flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => handleOpenProject(project, '/code')}
                            title="View Generated Code"
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900 transition cursor-pointer"
                          >
                            <Code2 className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleOpenProject(project, '/sandbox')}
                            title="Sandbox Testing"
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-violet-700 transition cursor-pointer"
                          >
                            <FlaskConical className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleOpenProject(project, '/deploy')}
                            title="Production Deployment Approval"
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-emerald-600 transition cursor-pointer"
                          >
                            <Rocket className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleOpenProject(project)}
                            className="ml-1 inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-violet-300 hover:text-violet-700 transition cursor-pointer"
                          >
                            Open
                            <ExternalLink className="h-3 w-3" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Failure Diagnostics Modal */}
      <Modal
        open={Boolean(inspectingFailed)}
        onClose={() => setInspectingFailed(null)}
        title={`${inspectingFailed?.name || ''} — Sandbox Diagnostics`}
        subtitle="Captured sandbox trace and deployment safeguard status"
        footer={
          <>
            <Button variant="outline" size="sm" onClick={() => setInspectingFailed(null)}>
              Close
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                const proj = inspectingFailed;
                setInspectingFailed(null);
                if (proj) handleOpenProject(proj, '/sandbox');
              }}
            >
              Remediate in Sandbox
            </Button>
          </>
        }
      >
        {inspectingFailed && (
          <div className="space-y-4 text-xs">
            <SecurityAlert tone="danger" title="Production Deployment Locked">
              {inspectingFailed.failureReason}
            </SecurityAlert>
            <div className="rounded-xl bg-[#0A1022] p-3.5 font-mono text-rose-300 space-y-1">
              {(inspectingFailed.sandbox?.logs || []).map((line, i) => (
                <div key={i}>{line}</div>
              ))}
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}

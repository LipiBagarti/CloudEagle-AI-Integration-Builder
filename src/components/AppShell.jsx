import React, { useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  Link2,
  SlidersHorizontal,
  Code2,
  ShieldAlert,
  FlaskConical,
  Wrench,
  Rocket,
  Activity,
  History,
  Menu,
  X,
  Plus,
  RotateCcw,
  Sparkles,
  ChevronDown,
  ShieldCheck,
  Database,
  RefreshCw,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { StatusBadge } from './StatusBadge';
import { Button, Modal, ProgressStepper } from './ui';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, section: 'workspace', step: null },
  { to: '/connect', label: 'Connect Application', icon: Link2, section: 'pipeline', step: '01' },
  { to: '/configure', label: 'Configure Integration', icon: SlidersHorizontal, section: 'pipeline', step: '02' },
  { to: '/code', label: 'AI Code Generation', icon: Code2, section: 'pipeline', step: '03' },
  { to: '/security', label: 'Security Scan', icon: ShieldAlert, section: 'pipeline', step: '04' },
  { to: '/sandbox', label: 'Sandbox Testing', icon: FlaskConical, section: 'pipeline', step: '05' },
  { to: '/debug', label: 'AI Debug & Fix', icon: Wrench, section: 'pipeline', step: '06' },
  { to: '/deploy', label: 'Production Approval', icon: Rocket, section: 'pipeline', step: '07' },
  { to: '/monitoring', label: 'Integration Monitoring', icon: Activity, section: 'operations', step: null },
  { to: '/audit-logs', label: 'Audit Logs', icon: History, section: 'operations', step: null },
];

export function AppShell({ children }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [resetModalOpen, setResetModalOpen] = useState(false);
  const {
    integrations,
    activeProject,
    backendStatus,
    syncWithBackend,
    setActiveProject,
    createNewIntegration,
    resetDemoData,
  } = useIntegrations();
  const navigate = useNavigate();
  const location = useLocation();

  const currentNav = NAV_ITEMS.find((n) => n.to === location.pathname) || NAV_ITEMS[0];

  const handleCreateNew = () => {
    createNewIntegration();
    setMobileOpen(false);
    navigate('/connect');
  };

  const handleConfirmReset = async () => {
    await resetDemoData();
    setResetModalOpen(false);
  };

  const docsDone = activeProject.docsStatus === 'completed';
  const codeDone = Boolean(activeProject.codeGeneration?.generatedAt);
  const sandboxPassed =
    activeProject.sandbox?.sandboxStatus !== 'unavailable' &&
    activeProject.sandbox?.tests?.every((t) => t.status === 'passed');
  const deployed = activeProject.status === 'deployed';

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#0A1022] text-slate-300 border-r border-slate-800/80">
      {/* Brand Header */}
      <div className="flex items-center justify-between px-5 py-5 border-b border-slate-800/80">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 text-white shadow-md shadow-violet-950/60">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-sm font-semibold tracking-tight text-white">
                IntegrateAI
              </span>
              <span className="rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-violet-300 border border-violet-500/30">
                Studio
              </span>
            </div>
            <p className="text-[11px] text-slate-400">SaaS Connector Platform</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Primary CTA */}
      <div className="px-4 pt-4 pb-2">
        <Button
          variant="primary"
          size="sm"
          icon={Plus}
          onClick={handleCreateNew}
          className="w-full py-2.5"
        >
          New Integration
        </Button>
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 space-y-1 px-3 py-3 overflow-y-auto scrollbar-dark" aria-label="Primary">
        <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Workspace
        </p>
        {NAV_ITEMS.slice(0, 1).map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `group flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? 'bg-violet-500/15 text-white ring-1 ring-inset ring-violet-500/35'
                    : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                }`
              }
            >
              {({ isActive }) => (
                <span className="flex items-center gap-3">
                  <Icon
                    className={`h-4 w-4 ${
                      isActive ? 'text-violet-400' : 'text-slate-400 group-hover:text-slate-200'
                    }`}
                  />
                  {item.label}
                </span>
              )}
            </NavLink>
          );
        })}

        <p className="px-3 pt-4 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Integration Pipeline
        </p>
        {NAV_ITEMS.filter((i) => i.section === 'pipeline').map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `group flex items-center justify-between rounded-xl px-3 py-2 text-xs sm:text-sm font-medium transition ${
                  isActive
                    ? 'bg-violet-500/15 text-white ring-1 ring-inset ring-violet-500/35'
                    : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <span className="flex items-center gap-2.5 min-w-0">
                    <Icon
                      className={`h-4 w-4 shrink-0 ${
                        isActive ? 'text-violet-400' : 'text-slate-400 group-hover:text-slate-200'
                      }`}
                    />
                    <span className="truncate">{item.label}</span>
                  </span>
                  {item.step && (
                    <span
                      className={`ml-2 shrink-0 text-[10px] font-mono tabular-nums px-1.5 py-0.5 rounded ${
                        isActive
                          ? 'bg-violet-500/25 text-violet-200'
                          : 'bg-slate-800/90 text-slate-500'
                      }`}
                    >
                      {item.step}
                    </span>
                  )}
                </>
              )}
            </NavLink>
          );
        })}

        <p className="px-3 pt-4 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Monitoring &amp; Audit
        </p>
        {NAV_ITEMS.filter((i) => i.section === 'operations').map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `group flex items-center justify-between rounded-xl px-3 py-2 text-xs sm:text-sm font-medium transition ${
                  isActive
                    ? 'bg-violet-500/15 text-white ring-1 ring-inset ring-violet-500/35'
                    : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                }`
              }
            >
              {({ isActive }) => (
                <span className="flex items-center gap-2.5 min-w-0">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      isActive ? 'text-violet-400' : 'text-slate-400 group-hover:text-slate-200'
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* Active Build Context Card */}
      <div className="p-3 border-t border-slate-800/80 space-y-2.5">
        <div className="rounded-xl bg-[#111932] border border-slate-800 p-3">
          <div className="flex items-center justify-between gap-2 mb-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Active Build
            </span>
            <span className="text-[10px] font-mono text-violet-300">
              {activeProject.codeGeneration?.version || 'v1.0'}
            </span>
          </div>
          <p className="text-sm font-semibold text-white truncate">
            {activeProject.name || 'Untitled Integration'}
          </p>
          <p className="text-[11px] text-slate-400 truncate mb-2.5">
            {activeProject.config?.language === 'python'
              ? 'Python 3.11+'
              : activeProject.config?.language === 'typescript'
              ? 'TypeScript'
              : 'Go 1.22+'}{' '}
            · {Object.values(activeProject.config?.features || {}).filter(Boolean).length}/6 modules
          </p>
          <div className="grid grid-cols-4 gap-1">
            <div
              title="Docs Analyzed"
              className={`h-1.5 rounded-full ${docsDone ? 'bg-violet-500' : 'bg-slate-700'}`}
            />
            <div
              title="Code Generated"
              className={`h-1.5 rounded-full ${codeDone ? 'bg-violet-500' : 'bg-slate-700'}`}
            />
            <div
              title="Sandbox Passed"
              className={`h-1.5 rounded-full ${
                sandboxPassed
                  ? 'bg-emerald-500'
                  : activeProject.status === 'failed'
                  ? 'bg-rose-500'
                  : 'bg-slate-700'
              }`}
            />
            <div
              title="Production Deployed"
              className={`h-1.5 rounded-full ${deployed ? 'bg-emerald-500' : 'bg-slate-700'}`}
            />
          </div>
        </div>

        <button
          type="button"
          onClick={() => setResetModalOpen(true)}
          className="flex w-full items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-slate-400 hover:bg-slate-800/70 hover:text-slate-200 transition cursor-pointer"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Demo Data
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* Desktop Fixed Sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:flex lg:w-68 lg:flex-col z-30">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer Overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#070B18]/65 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative w-72 max-w-xs h-full z-10">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex flex-1 flex-col lg:pl-68 min-w-0">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-4 border-b border-slate-200/90 bg-white/95 px-4 sm:px-6 lg:px-8 backdrop-blur-sm">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex items-center gap-2 text-sm text-slate-500 min-w-0">
              <span className="hidden sm:inline font-medium text-slate-400">IntegrateAI</span>
              <span className="hidden sm:inline text-slate-300">/</span>
              <span className="font-semibold text-slate-900 truncate">{currentNav.label}</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {backendStatus === 'connected' ? (
              <a
                href="http://127.0.0.1:8000/docs"
                target="_blank"
                rel="noreferrer"
                title="FastAPI SQLite backend connected — Open Swagger API Docs"
                className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100 transition"
              >
                <Database className="h-3.5 w-3.5 text-emerald-600" />
                <span>FastAPI Connected</span>
              </a>
            ) : (
              <button
                type="button"
                onClick={syncWithBackend}
                title="Running standalone with local demo storage. Click to retry FastAPI connection."
                className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition cursor-pointer"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 text-slate-500 ${
                    backendStatus === 'checking' ? 'animate-spin' : ''
                  }`}
                />
                <span>{backendStatus === 'checking' ? 'Connecting API...' : 'Standalone Mode'}</span>
              </button>
            )}

            <div className="hidden xl:flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600">
              <ShieldCheck className="h-3.5 w-3.5 text-violet-600" />
              <span>Guardrails Active</span>
            </div>

            <div className="relative flex items-center">
              <label htmlFor="active-project-switcher" className="sr-only">
                Active Integration Project
              </label>
              <select
                id="active-project-switcher"
                value={activeProject.id}
                onChange={(e) => setActiveProject(e.target.value)}
                className="appearance-none rounded-xl border border-slate-200 bg-white pl-3 pr-8 py-1.5 text-xs font-semibold text-slate-800 shadow-2xs hover:border-slate-300 focus:border-violet-500 focus:outline-none focus:ring-4 focus:ring-violet-500/10 cursor-pointer"
              >
                {integrations.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.name || 'Untitled Integration'} ({proj.status.replace('_', ' ')})
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-2.5 h-3.5 w-3.5 text-slate-400" />
            </div>

            <div className="hidden sm:block">
              <StatusBadge status={activeProject.status} />
            </div>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8 max-w-[1440px] w-full mx-auto">
          <ProgressStepper />
          {children}
        </main>
      </div>

      <Modal
        open={resetModalOpen}
        onClose={() => setResetModalOpen(false)}
        title="Reset Workspace to Demo Baseline"
        subtitle="Restore Calendly, Slack Enterprise, HubSpot CRM, Figma, Linear, Notion, and Zoom demo connectors."
        footer={
          <>
            <Button variant="outline" size="sm" onClick={() => setResetModalOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" size="sm" onClick={handleConfirmReset}>
              Confirm Reset
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600 leading-relaxed">
          This restores the initial 7 SaaS integrations (with <strong>Calendly</strong> active at{' '}
          <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs font-mono">v1.2</code> ready
          for review and deployment). Any temporary drafts or edits will be cleared.
        </p>
      </Modal>
    </div>
  );
}

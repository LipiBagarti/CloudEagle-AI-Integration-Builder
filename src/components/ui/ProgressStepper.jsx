import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Check } from 'lucide-react';
import { useIntegrations } from '../../context/IntegrationContext';

const PIPELINE_STEPS = [
  { path: '/connect', step: '01', label: 'Connect App' },
  { path: '/configure', step: '02', label: 'Configure' },
  { path: '/code', step: '03', label: 'Code Gen' },
  { path: '/security', step: '04', label: 'Security Scan' },
  { path: '/sandbox', step: '05', label: 'Sandbox Test' },
  { path: '/debug', step: '06', label: 'AI Debug' },
  { path: '/deploy', step: '07', label: 'Approval' },
];

export function ProgressStepper() {
  const location = useLocation();
  const navigate = useNavigate();
  const { activeProject } = useIntegrations();

  if (['/', '/monitoring', '/audit-logs'].includes(location.pathname)) return null;

  const currentIdx = PIPELINE_STEPS.findIndex((s) => s.path === location.pathname);
  const docsDone = activeProject.docsStatus === 'completed';
  const codeDone = Boolean(activeProject.codeGeneration?.generatedAt);
  const securityPassed = !activeProject.codeGeneration?.validation?.sandbox_blocked;
  const sandboxPassed =
    activeProject.sandbox?.sandboxStatus !== 'unavailable' &&
    activeProject.sandbox?.sandboxStatus !== 'security_blocked' &&
    activeProject.sandbox?.tests?.every((t) => t.status === 'passed');
  const deployed = activeProject.status === 'deployed';

  const completedFlags = [
    docsDone,
    docsDone,
    codeDone,
    codeDone && securityPassed,
    sandboxPassed,
    sandboxPassed,
    deployed || activeProject.deployment?.approvalDecision === 'approved',
  ];

  return (
    <div className="mb-6 rounded-2xl border border-slate-200/90 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 pr-2">
          <span className="inline-flex h-6 w-6 items-center justify-center rounded-lg bg-[#0A1022] font-mono text-[10px] font-bold text-white">
            {(activeProject.name || 'IN').slice(0, 2).toUpperCase()}
          </span>
          <span className="text-slate-900 truncate max-w-[140px]">
            {activeProject.name || 'New Integration'}
          </span>
        </div>

        <ol className="flex flex-1 flex-wrap items-center gap-1 sm:gap-1.5">
          {PIPELINE_STEPS.map((item, idx) => {
            const isCurrent = idx === currentIdx;
            const isDone = completedFlags[idx];
            return (
              <li key={item.path} className="flex items-center gap-1 sm:gap-1.5">
                <button
                  type="button"
                  onClick={() => navigate(item.path)}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-2 py-1.5 text-xs font-medium transition cursor-pointer ${
                    isCurrent
                      ? 'bg-violet-50 text-violet-800 ring-1 ring-inset ring-violet-300 font-semibold'
                      : isDone
                      ? 'text-slate-700 hover:bg-slate-50'
                      : 'text-slate-500 hover:bg-slate-50 hover:text-slate-800'
                  }`}
                >
                  <span
                    className={`flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-mono font-semibold ${
                      isCurrent
                        ? 'bg-violet-700 text-white'
                        : isDone
                        ? 'bg-emerald-100 text-emerald-700'
                        : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {isDone && !isCurrent ? <Check className="h-3 w-3" /> : item.step}
                  </span>
                  <span className="hidden xl:inline">{item.label}</span>
                </button>
                {idx < PIPELINE_STEPS.length - 1 && (
                  <span className="hidden sm:inline-block h-px w-3 bg-slate-200" />
                )}
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}

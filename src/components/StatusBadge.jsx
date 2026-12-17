import React from 'react';

const STATUS_STYLES = {
  deployed: {
    bg: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    dot: 'bg-emerald-500',
    label: 'Deployed',
  },
  sandbox_passed: {
    bg: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/20',
    dot: 'bg-violet-600',
    label: 'Sandbox Passed',
  },
  configured: {
    bg: 'bg-sky-50 text-sky-700 ring-1 ring-inset ring-sky-600/20',
    dot: 'bg-sky-500',
    label: 'Configured',
  },
  failed: {
    bg: 'bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-600/20',
    dot: 'bg-rose-500',
    label: 'Failed',
  },
  draft: {
    bg: 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-500/20',
    dot: 'bg-slate-400',
    label: 'Draft',
  },
  passed: {
    bg: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    dot: 'bg-emerald-500',
    label: 'Passed',
  },
  completed: {
    bg: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    dot: 'bg-emerald-500',
    label: 'Completed',
  },
  analyzing: {
    bg: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/20',
    dot: 'bg-violet-600 animate-pulse',
    label: 'Analyzing',
  },
  running: {
    bg: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/20',
    dot: 'bg-violet-600 animate-pulse',
    label: 'Running',
  },
  pending: {
    bg: 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-500/20',
    dot: 'bg-slate-400',
    label: 'Pending',
  },
  idle: {
    bg: 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-500/20',
    dot: 'bg-slate-400',
    label: 'Idle',
  },
  unavailable: {
    bg: 'bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-600/25',
    dot: 'bg-amber-500',
    label: 'Unavailable',
  },
  security_blocked: {
    bg: 'bg-rose-50 text-rose-800 ring-1 ring-inset ring-rose-600/25',
    dot: 'bg-rose-600',
    label: 'Security Blocked',
  },
  blocked: {
    bg: 'bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-600/20',
    dot: 'bg-rose-500',
    label: 'Blocked',
  },
  ready: {
    bg: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    dot: 'bg-emerald-500',
    label: 'Ready for Production',
  },
  awaiting_approval: {
    bg: 'bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-600/20',
    dot: 'bg-amber-500',
    label: 'Ready for Approval',
  },
  approved: {
    bg: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/25',
    dot: 'bg-violet-600',
    label: 'Approved',
  },
  rejected: {
    bg: 'bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-600/20',
    dot: 'bg-rose-500',
    label: 'Rejected',
  },
  changes_requested: {
    bg: 'bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-600/25',
    dot: 'bg-amber-500',
    label: 'Changes Requested',
  },
  healthy: {
    bg: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    dot: 'bg-emerald-500',
    label: 'Healthy',
  },
  degraded: {
    bg: 'bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-600/25',
    dot: 'bg-amber-500',
    label: 'Awaiting Approval',
  },
  failing: {
    bg: 'bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-600/20',
    dot: 'bg-rose-500',
    label: 'Failing',
  },
};

export function StatusBadge({ status, label }) {
  const cfg = STATUS_STYLES[status] || STATUS_STYLES.pending;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${cfg.bg}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} />
      {label || cfg.label}
    </span>
  );
}

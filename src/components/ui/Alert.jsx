import React from 'react';
import { AlertTriangle, CheckCircle2, Info, ShieldAlert, X } from 'lucide-react';

const TONES = {
  warning: {
    wrap: 'border-amber-200/90 bg-amber-50/80 text-amber-950',
    iconBg: 'bg-amber-100 text-amber-700',
    Icon: AlertTriangle,
  },
  danger: {
    wrap: 'border-rose-200/90 bg-rose-50/80 text-rose-950',
    iconBg: 'bg-rose-100 text-rose-700',
    Icon: ShieldAlert,
  },
  info: {
    wrap: 'border-violet-200/80 bg-violet-50/60 text-slate-900',
    iconBg: 'bg-violet-100 text-violet-700',
    Icon: Info,
  },
  success: {
    wrap: 'border-emerald-200/90 bg-emerald-50/70 text-emerald-950',
    iconBg: 'bg-emerald-100 text-emerald-700',
    Icon: CheckCircle2,
  },
};

export function SecurityAlert({
  tone = 'warning',
  title,
  children,
  action,
  onDismiss,
  className = '',
}) {
  const cfg = TONES[tone] || TONES.warning;
  const Icon = cfg.Icon;

  return (
    <div
      className={`rounded-2xl border p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3 ${cfg.wrap} ${className}`}
    >
      <div className="flex items-start gap-3 min-w-0">
        <div
          className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${cfg.iconBg}`}
        >
          <Icon className="h-4 w-4" />
        </div>
        <div className="min-w-0 space-y-0.5">
          {title && <p className="text-sm font-semibold leading-snug">{title}</p>}
          <div className="text-xs leading-relaxed opacity-90">{children}</div>
        </div>
      </div>
      {(action || onDismiss) && (
        <div className="flex items-center gap-2 shrink-0">
          {action}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="rounded-lg p-1 hover:bg-black/5 transition cursor-pointer"
              aria-label="Dismiss alert"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}

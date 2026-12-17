import React from 'react';

export function Card({ children, variant = 'light', className = '', ...props }) {
  const surface =
    variant === 'navy'
      ? 'bg-gradient-to-br from-[#0A1022] to-[#131C35] border-slate-800 text-white'
      : 'bg-white border-slate-200/90 text-slate-900 shadow-[0_1px_2px_rgba(15,23,42,0.04)]';

  return (
    <div className={`rounded-2xl border ${surface} ${className}`} {...props}>
      {children}
    </div>
  );
}

export function CardHeader({ title, description, badge, action, className = '' }) {
  return (
    <div
      className={`flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between border-b border-slate-100 px-6 py-4 ${className}`}
    >
      <div className="space-y-0.5 min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm sm:text-base font-semibold tracking-tight text-slate-900">
            {title}
          </h2>
          {badge}
        </div>
        {description && <p className="text-xs text-slate-500">{description}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

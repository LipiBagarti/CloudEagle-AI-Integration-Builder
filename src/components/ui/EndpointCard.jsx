import React from 'react';
import { ChevronDown, ChevronRight, FileCode } from 'lucide-react';

const METHOD_COLORS = {
  GET: 'bg-violet-50 text-violet-700 ring-violet-200',
  POST: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  PUT: 'bg-amber-50 text-amber-700 ring-amber-200',
  PATCH: 'bg-sky-50 text-sky-700 ring-sky-200',
  DELETE: 'bg-rose-50 text-rose-700 ring-rose-200',
};

export function EndpointDetailsPanel({ endpoint }) {
  const params = endpoint.parameters || [];
  const resps = endpoint.response_schemas || [];
  if (params.length === 0 && resps.length === 0) return null;

  return (
    <div className="space-y-3 text-xs">
      {params.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            Request Parameters ({params.length})
          </p>
          <div className="space-y-1.5">
            {params.map((p) => (
              <div
                key={`${p.location}-${p.name}`}
                className="flex flex-wrap items-center gap-2 rounded-lg bg-white border border-slate-200 px-3 py-1.5"
              >
                <span className="font-mono font-semibold text-slate-900">{p.name}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                  {p.location} · {p.param_type}
                </span>
                {p.required && (
                  <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 ring-1 ring-amber-200">
                    required
                  </span>
                )}
                {p.description && <span className="text-slate-500">{p.description}</span>}
              </div>
            ))}
          </div>
        </div>
      )}

      {resps.length > 0 && (
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
            Response Schemas ({resps.length})
          </p>
          <div className="space-y-1.5">
            {resps.map((r, idx) => (
              <div
                key={`${r.status_code}-${idx}`}
                className="rounded-lg bg-white border border-slate-200 px-3 py-2 space-y-1.5"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-emerald-50 px-1.5 py-0.5 font-mono text-[10px] font-bold text-emerald-700 ring-1 ring-emerald-200">
                    HTTP {r.status_code}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">{r.content_type}</span>
                  {r.description && <span className="text-slate-600">{r.description}</span>}
                </div>
                {r.fields && r.fields.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {r.fields.map((fld) => (
                      <span
                        key={fld}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                      >
                        {fld}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function EndpointCard({ endpoint, expanded, onToggle }) {
  const params = endpoint.parameters || [];
  const resps = endpoint.response_schemas || [];
  const hasDetails = params.length > 0 || resps.length > 0;
  const methodBadge =
    METHOD_COLORS[endpoint.method] || 'bg-slate-100 text-slate-700 ring-slate-200';

  return (
    <div className="rounded-xl border border-slate-200/90 bg-white overflow-hidden transition hover:border-slate-300">
      <button
        type="button"
        onClick={onToggle}
        className="flex w-full flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-3 text-xs text-left hover:bg-slate-50/70 transition cursor-pointer"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          {hasDetails ? (
            expanded ? (
              <ChevronDown className="h-3.5 w-3.5 text-violet-600 shrink-0" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400 shrink-0" />
            )
          ) : (
            <FileCode className="h-3.5 w-3.5 text-slate-300 shrink-0" />
          )}
          <span
            className={`rounded-md px-2 py-0.5 font-mono text-[10px] font-bold ring-1 ring-inset shrink-0 ${methodBadge}`}
          >
            {endpoint.method}
          </span>
          <span className="font-mono font-semibold text-slate-900 truncate">
            {endpoint.path}
          </span>
        </div>
        <div className="flex items-center gap-2 sm:justify-end">
          <span className="text-slate-500 truncate max-w-xs">{endpoint.purpose}</span>
          {params.length > 0 && (
            <span className="hidden md:inline rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[10px] text-slate-600">
              {params.length} params
            </span>
          )}
        </div>
      </button>

      {expanded && hasDetails && (
        <div className="border-t border-slate-100 bg-slate-50/80 px-4 py-3.5">
          <EndpointDetailsPanel endpoint={endpoint} />
        </div>
      )}
    </div>
  );
}

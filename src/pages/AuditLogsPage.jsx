import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { History, RefreshCw, Search, ShieldCheck, ArrowUpRight } from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SelectInput } from '../components/ui';

export function AuditLogsPage() {
  const { integrations, setActiveProject, fetchAuditLogs } = useIntegrations();
  const navigate = useNavigate();

  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [eventFilter, setEventFilter] = useState('ALL');
  const [integrationFilter, setIntegrationFilter] = useState('ALL');

  const loadLogs = async () => {
    setLoading(true);
    try {
      const data = await fetchAuditLogs({
        integrationId: integrationFilter === 'ALL' ? null : integrationFilter,
        eventType: eventFilter === 'ALL' ? null : eventFilter,
      });
      setLogs(data.logs || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadLogs();
  }, [fetchAuditLogs, integrationFilter, eventFilter]);

  const filteredLogs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return logs;
    return logs.filter(
      (entry) =>
        (entry.integration_name || '').toLowerCase().includes(q) ||
        (entry.event_type || '').toLowerCase().includes(q) ||
        (entry.summary || '').toLowerCase().includes(q) ||
        (entry.status || '').toLowerCase().includes(q)
    );
  }, [logs, searchQuery]);

  const uniqueEventTypes = useMemo(() => {
    const base = new Set([
      'DOC_ANALYZED',
      'CONFIG_UPDATED',
      'CODE_GENERATED',
      'SECURITY_SCAN',
      'CODE_FIX_APPLIED',
      'SANDBOX_EXECUTION_COMPLETED',
      'SANDBOX_EXECUTION_FAILED',
      'SANDBOX_UNAVAILABLE',
      'SANDBOX_SCAN_BLOCKED',
      'DEPLOYMENT_APPROVED_REVIEW',
      'DEPLOYMENT_REJECTED',
      'DEPLOYMENT_CHANGES_REQUESTED',
      'DEPLOYMENT_APPROVED',
      'DEPLOYMENT_BLOCKED',
    ]);
    logs.forEach((l) => l.event_type && base.add(l.event_type));
    return Array.from(base);
  }, [logs]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Audit Logs"
        description="Immutable security & lifecycle log recording documentation submissions, code generation, security scans, sandbox runs, AI patches, and human approvals."
        badge={<StatusBadge status="passed" label={`${filteredLogs.length} Events`} />}
        actions={
          <Button variant="outline" size="sm" icon={RefreshCw} loading={loading} onClick={loadLogs}>
            Refresh Logs
          </Button>
        }
      />

      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12 items-end">
          <div className="md:col-span-5">
            <label className="block text-xs font-semibold text-slate-700 mb-1.5">
              Search Event Log
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter by summary, event type, status..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50 pl-9 pr-3 py-2 text-xs text-slate-900 focus:border-violet-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-violet-500/15"
              />
            </div>
          </div>

          <div className="md:col-span-3">
            <SelectInput
              id="audit-integration-filter"
              label="Integration"
              value={integrationFilter}
              onChange={(e) => setIntegrationFilter(e.target.value)}
            >
              <option value="ALL">All Integrations</option>
              {integrations.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </SelectInput>
          </div>

          <div className="md:col-span-4">
            <SelectInput
              id="audit-event-filter"
              label="Event Type"
              value={eventFilter}
              onChange={(e) => setEventFilter(e.target.value)}
            >
              <option value="ALL">All Lifecycle Events</option>
              {uniqueEventTypes.map((ev) => (
                <option key={ev} value={ev}>
                  {ev}
                </option>
              ))}
            </SelectInput>
          </div>
        </div>
      </Card>

      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-violet-600" />
            <h2 className="text-base font-semibold text-slate-900">
              Audit Event Stream (Secrets Automatically Redacted)
            </h2>
          </div>
          <ShieldCheck className="h-4 w-4 text-emerald-600" />
        </div>

        {filteredLogs.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-500">
            No audit events matched the selected filters.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-xs">
              <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3 text-left">Timestamp (UTC)</th>
                  <th className="px-4 py-3 text-left">Integration</th>
                  <th className="px-4 py-3 text-left">Event</th>
                  <th className="px-4 py-3 text-left">Outcome</th>
                  <th className="px-5 py-3 text-left">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {filteredLogs.map((log, idx) => (
                  <tr key={`${log.id}-${idx}`} className="hover:bg-slate-50/70 transition">
                    <td className="px-5 py-3 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {log.created_at}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => {
                          setActiveProject(log.integration_id);
                          navigate('/deploy');
                        }}
                        className="inline-flex items-center gap-1 font-semibold text-slate-900 hover:text-violet-700 cursor-pointer"
                      >
                        {log.integration_name || log.integration_id}
                        <ArrowUpRight className="h-3 w-3 text-slate-400" />
                      </button>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-800">
                        {log.event_type}
                      </span>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <StatusBadge status={log.status} label={log.status} />
                    </td>
                    <td className="px-5 py-3 text-slate-600">{log.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

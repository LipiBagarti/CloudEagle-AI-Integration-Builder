import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  Gauge,
  RotateCw,
  Clock,
  ArrowUpRight,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SecurityAlert } from '../components/ui';

export function MonitoringPage() {
  const { setActiveProject, fetchMonitoringData } = useIntegrations();
  const navigate = useNavigate();

  const [snapshot, setSnapshot] = useState(null);
  const [loading, setLoading] = useState(true);
  const [healthFilter, setHealthFilter] = useState('ALL');

  const refresh = async () => {
    setLoading(true);
    try {
      const data = await fetchMonitoringData();
      setSnapshot(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, [fetchMonitoringData]);

  const items = snapshot?.items || [];
  const filteredItems = items.filter((item) =>
    healthFilter === 'ALL' ? true : item.health === healthFilter
  );
  const summary = snapshot?.summary || {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="Integration Monitoring"
        description="Track connector synchronization health, API request throughput, rate-limit headroom, retry posture, and recent errors."
        badge={<StatusBadge status="completed" label="Sample / Simulated Telemetry" />}
        actions={
          <Button variant="outline" size="sm" icon={RefreshCw} loading={loading} onClick={refresh}>
            Refresh Telemetry
          </Button>
        }
      />

      <SecurityAlert
        tone="warning"
        title={
          snapshot?.telemetry_label ||
          'Mock / Sample Telemetry — Simulated API request & sync counters'
        }
      >
        Sync volume, request counts, and rate-limit headroom combine live SQLite connector status with clearly labelled prototype telemetry because no external SaaS worker cron is running locally.
      </SecurityAlert>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Total Requests (Sample)
          </span>
          <p className="mt-1 text-2xl font-bold text-slate-900 tabular-nums">
            {(summary.total_requests ?? 0).toLocaleString()}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Successful Requests
          </span>
          <p className="mt-1 text-2xl font-bold text-emerald-600 tabular-nums">
            {(summary.successful_requests ?? 0).toLocaleString()}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Failed Requests
          </span>
          <p className="mt-1 text-2xl font-bold text-rose-600 tabular-nums">
            {(summary.failed_requests ?? 0).toLocaleString()}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Healthy Integrations
          </span>
          <p className="mt-1 text-2xl font-bold text-violet-700 tabular-nums">
            {summary.healthy_count ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Failing / Alerting
          </span>
          <p className="mt-1 text-2xl font-bold text-rose-600 tabular-nums">
            {summary.failing_count ?? 0}
          </p>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-violet-600" />
            <h2 className="text-base font-semibold text-slate-900">
              Connector Health &amp; Sync Posture ({filteredItems.length})
            </h2>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {['ALL', 'healthy', 'degraded', 'failing', 'idle'].map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setHealthFilter(f)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium capitalize transition cursor-pointer ${
                  healthFilter === f
                    ? 'bg-[#0A1022] text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {f}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-5 py-3 text-left">Integration</th>
                <th className="px-4 py-3 text-left">Health</th>
                <th className="px-4 py-3 text-left">Requests (OK / Fail)</th>
                <th className="px-4 py-3 text-left">Rate Limit</th>
                <th className="px-4 py-3 text-left">Retry Status</th>
                <th className="px-4 py-3 text-left">Last Sync</th>
                <th className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {filteredItems.map((item) => (
                <tr key={item.integration_id} className="hover:bg-slate-50/70 transition">
                  <td className="px-5 py-3.5">
                    <div className="font-semibold text-slate-900">{item.name}</div>
                    <div className="text-[11px] text-slate-500">{item.category}</div>
                    {item.recent_errors?.length > 0 && (
                      <div className="mt-1 inline-flex items-center gap-1 rounded bg-rose-50 px-2 py-0.5 text-[11px] text-rose-700">
                        <AlertTriangle className="h-3 w-3 shrink-0" />
                        <span className="truncate max-w-xs">{item.recent_errors[0]}</span>
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap">
                    <StatusBadge status={item.health} />
                  </td>
                  <td className="px-4 py-3.5 font-mono whitespace-nowrap">
                    <span className="text-slate-900 font-semibold">{item.total_requests}</span>{' '}
                    <span className="text-emerald-600">({item.successful_requests} ok</span>
                    {' / '}
                    <span className={item.failed_requests > 0 ? 'text-rose-600' : 'text-slate-400'}>
                      {item.failed_requests} fail)
                    </span>
                  </td>
                  <td className="px-4 py-3.5">
                    <div className="flex items-center gap-1.5 text-slate-800 font-mono">
                      <Gauge className="h-3.5 w-3.5 text-violet-600 shrink-0" />
                      {item.rate_limit_remaining}
                    </div>
                    <div className="text-[11px] text-slate-400 truncate max-w-[180px]">
                      {item.rate_limit_ceiling}
                    </div>
                  </td>
                  <td className="px-4 py-3.5">
                    <span className="inline-flex items-center gap-1 text-slate-700">
                      <RotateCw className="h-3 w-3 text-slate-400" />
                      {item.retry_status}
                    </span>
                  </td>
                  <td className="px-4 py-3.5 whitespace-nowrap text-slate-500">
                    <span className="inline-flex items-center gap-1 font-mono text-[11px]">
                      <Clock className="h-3 w-3 text-slate-400" />
                      {item.last_sync_at || 'Not synced'}
                    </span>
                  </td>
                  <td className="px-5 py-3.5 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => {
                        setActiveProject(item.integration_id);
                        navigate(item.health === 'failing' ? '/debug' : '/deploy');
                      }}
                      className="inline-flex items-center gap-1 font-semibold text-violet-700 hover:text-violet-600 cursor-pointer"
                    >
                      {item.health === 'failing' ? 'Debug Fix' : 'Inspect'}
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

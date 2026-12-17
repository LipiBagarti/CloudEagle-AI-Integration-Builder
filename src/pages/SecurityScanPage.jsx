import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ShieldCheck,
  ShieldAlert,
  Play,
  ArrowRight,
  Wrench,
  FileWarning,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Lock,
  Sparkles,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { generateIntegrationFiles } from '../utils/codeGenerator';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, SecurityAlert } from '../components/ui';

const SEVERITY_BADGE = {
  critical: 'bg-rose-50 text-rose-800 ring-rose-200',
  high: 'bg-amber-50 text-amber-800 ring-amber-200',
  medium: 'bg-sky-50 text-sky-800 ring-sky-200',
  low: 'bg-slate-100 text-slate-700 ring-slate-200',
  warning: 'bg-sky-50 text-sky-800 ring-sky-200',
  info: 'bg-slate-100 text-slate-600 ring-slate-200',
};

const CHECK_CATEGORIES = [
  'Hardcoded API keys & passwords',
  'Exposed secrets & .env.example validation',
  'Unsafe code execution (eval, exec, subprocess)',
  'Insecure HTTP connections & TLS verification',
  'Dangerous or unpinned dependencies',
  'Excessive OAuth API permissions & wildcard scopes',
  'Sensitive information in logs',
];

export function SecurityScanPage() {
  const { activeProject, runSecurityScan } = useIntegrations();
  const navigate = useNavigate();

  const files = useMemo(() => {
    if (Array.isArray(activeProject.files) && activeProject.files.length > 0) {
      return activeProject.files;
    }
    return generateIntegrationFiles(activeProject);
  }, [activeProject]);

  const [report, setReport] = useState(activeProject.codeGeneration?.validation || null);
  const [isScanning, setIsScanning] = useState(false);
  const [scanError, setScanError] = useState('');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [isDemoPreview, setIsDemoPreview] = useState(false);

  useEffect(() => {
    setReport(activeProject.codeGeneration?.validation || null);
    setIsDemoPreview(false);
    setScanError('');
    setSeverityFilter('ALL');
  }, [activeProject.id, activeProject.codeGeneration?.validation]);

  const handleRunScan = async () => {
    setScanError('');
    setIsScanning(true);
    setIsDemoPreview(false);
    try {
      const res = await runSecurityScan(activeProject.id);
      setReport(res);
    } catch (err) {
      setScanError(err?.message || 'Security scan failed.');
    } finally {
      setIsScanning(false);
    }
  };

  const handleSampleVulnerabilityScan = async () => {
    setScanError('');
    setIsScanning(true);
    setIsDemoPreview(true);
    try {
      const sampleBadFiles = [
        {
          path: 'sample_insecure_connector/client.py',
          name: 'client.py',
          folder: 'sample_insecure_connector',
          language: 'python',
          module_key: 'apiClient',
          content:
            'import httpx\nimport logging\n\nAPI_KEY = "sk-live-sampleSecretDoNotUse12345"\nSCOPE = "admin org:admin"\n\ndef call_api(token):\n    logging.info(f"Sending request with access_token={token}")\n    return httpx.get("http://api.insecure-saas.com/users", verify=False)\n',
        },
        {
          path: 'requirements.txt',
          name: 'requirements.txt',
          folder: 'root',
          language: 'plaintext',
          module_key: 'core',
          content: 'httpx\npickle5==0.0.12\n',
        },
      ];
      const res = await runSecurityScan(activeProject.id, sampleBadFiles);
      setReport(res);
    } catch (err) {
      setScanError(err?.message || 'Demo vulnerability scan failed.');
    } finally {
      setIsScanning(false);
    }
  };

  const counts = report?.severity_counts || {
    critical: (report?.security_findings || []).filter((f) => f.severity === 'critical').length,
    high: (report?.security_findings || []).filter((f) => f.severity === 'high').length,
    medium: (report?.security_findings || []).filter(
      (f) => f.severity === 'medium' || f.severity === 'warning'
    ).length,
    low: (report?.security_findings || []).filter((f) => f.severity === 'low').length,
  };

  const score = report?.security_score ?? 100;
  const grade = report?.grade || 'A';
  const sandboxBlocked = Boolean(report?.sandbox_blocked || counts.critical > 0);
  const findings = report?.security_findings || [];

  const filteredFindings = useMemo(() => {
    if (severityFilter === 'ALL') return findings;
    return findings.filter((f) => {
      if (severityFilter === 'medium') return f.severity === 'medium' || f.severity === 'warning';
      return f.severity === severityFilter;
    });
  }, [findings, severityFilter]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Security Scan"
        description={`Static application security analysis (SAST), dependency hygiene, and secret detection across ${files.length} generated file(s) for ${activeProject.name || 'this integration'}.`}
        badge={
          report ? (
            <StatusBadge
              status={sandboxBlocked ? 'security_blocked' : 'passed'}
              label={
                sandboxBlocked
                  ? `Blocked (${counts.critical} Critical)`
                  : `Score ${score}/100 · Grade ${grade}`
              }
            />
          ) : (
            <StatusBadge status="pending" label="Not Scanned" />
          )
        }
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="outline"
              size="sm"
              icon={Sparkles}
              loading={isScanning}
              onClick={handleSampleVulnerabilityScan}
              title="Run non-destructive preview scan against a sample vulnerable bundle"
            >
              Test Vulnerability Rules (Demo)
            </Button>
            <Button
              variant="navy"
              size="md"
              icon={Play}
              loading={isScanning}
              onClick={handleRunScan}
            >
              {isScanning ? 'Scanning Code...' : 'Run Security Scan'}
            </Button>
            <Button
              variant="primary"
              size="md"
              disabled={sandboxBlocked && !isDemoPreview}
              onClick={() => navigate('/sandbox')}
            >
              Sandbox Testing
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />

      {scanError && (
        <SecurityAlert tone="danger" title="Security Scan Error" onDismiss={() => setScanError('')}>
          {scanError}
        </SecurityAlert>
      )}

      {isDemoPreview && (
        <SecurityAlert
          tone="warning"
          title="Sample Vulnerable Code Preview Active (Non-Destructive)"
          action={
            <Button variant="outline" size="xs" onClick={handleRunScan}>
              Re-Scan Active Build
            </Button>
          }
        >
          Showing findings detected on an intentionally insecure sample bundle so you can verify Critical/High/Medium/Low detection and sandbox blocking without modifying your saved connector.
        </SecurityAlert>
      )}

      {/* Gate Status Alert */}
      {report && (
        <SecurityAlert
          tone={sandboxBlocked ? 'danger' : 'success'}
          title={
            sandboxBlocked
              ? 'Sandbox Execution Blocked — Critical Security Findings Detected'
              : 'Security Gate Cleared — Eligible for Isolated Sandbox Execution'
          }
          action={
            sandboxBlocked && !isDemoPreview ? (
              <Button variant="outline" size="xs" icon={Wrench} onClick={() => navigate('/debug')}>
                Fix in AI Debug
              </Button>
            ) : null
          }
        >
          {sandboxBlocked
            ? `${counts.critical} critical issue(s) detected. IntegrateAI enforces a strict security gate preventing code with hardcoded secrets, TLS bypass, or unsafe primitives from launching inside the sandbox container.`
            : `${report.summary}${report.scanned_at ? ` (Scanned at ${report.scanned_at})` : ''}`}
        </SecurityAlert>
      )}

      {/* Score & Severity Summary Grid */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <Card variant="navy" className="p-4 col-span-2 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Security Score
            </p>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-3xl font-bold text-white tabular-nums">{score}</span>
              <span className="text-xs font-mono text-slate-400">/ 100</span>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              {files.length} files analyzed · Static AST + Policy
            </p>
          </div>
          <div
            className={`flex h-14 w-14 items-center justify-center rounded-2xl font-mono text-2xl font-bold border ${
              sandboxBlocked
                ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                : score >= 90
                ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                : 'bg-violet-500/20 text-violet-200 border-violet-400/40'
            }`}
          >
            {grade}
          </div>
        </Card>

        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Critical
          </span>
          <p className="mt-1 text-2xl font-bold text-rose-600 tabular-nums">{counts.critical}</p>
          <p className="text-[11px] text-slate-400 mt-0.5">Blocks sandbox</p>
        </Card>

        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            High
          </span>
          <p className="mt-1 text-2xl font-bold text-amber-600 tabular-nums">{counts.high}</p>
          <p className="text-[11px] text-slate-400 mt-0.5">Urgent fix</p>
        </Card>

        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Medium
          </span>
          <p className="mt-1 text-2xl font-bold text-sky-600 tabular-nums">{counts.medium}</p>
          <p className="text-[11px] text-slate-400 mt-0.5">Hardening</p>
        </Card>

        <Card className="p-4">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Low
          </span>
          <p className="mt-1 text-2xl font-bold text-slate-700 tabular-nums">{counts.low}</p>
          <p className="text-[11px] text-slate-400 mt-0.5">Best practice</p>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Findings List */}
        <div className="lg:col-span-8 space-y-4">
          <Card className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Security Findings ({filteredFindings.length})
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  File path, line location, vulnerability explanation, and remediation steps.
                </p>
              </div>
              <div className="flex flex-wrap gap-1">
                {['ALL', 'critical', 'high', 'medium', 'low'].map((sev) => (
                  <button
                    key={sev}
                    type="button"
                    onClick={() => setSeverityFilter(sev)}
                    className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold capitalize transition cursor-pointer ${
                      severityFilter === sev
                        ? 'bg-[#0A1022] text-white'
                        : 'bg-slate-100 text-slate-600 hover:bg-slate-200/70'
                    }`}
                  >
                    {sev}
                  </button>
                ))}
              </div>
            </div>

            {filteredFindings.length === 0 ? (
              <div className="rounded-xl border border-dashed border-emerald-200 bg-emerald-50/40 p-8 text-center">
                <ShieldCheck className="h-8 w-8 text-emerald-600 mx-auto mb-2" />
                <p className="text-sm font-semibold text-slate-900">
                  No security vulnerabilities matched this filter
                </p>
                <p className="text-xs text-slate-500 mt-1">
                  All scanned source files enforce environment credential loading, HTTPS transport, safe AST primitives, and redacted logs.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {filteredFindings.map((finding, idx) => (
                  <div
                    key={`${finding.rule}-${finding.file_path}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        {finding.severity === 'critical' ? (
                          <XCircle className="h-4 w-4 text-rose-600 shrink-0" />
                        ) : finding.severity === 'high' ? (
                          <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                        ) : (
                          <FileWarning className="h-4 w-4 text-sky-600 shrink-0" />
                        )}
                        <span
                          className={`rounded-md px-2 py-0.5 font-mono text-[10px] font-bold uppercase ring-1 ring-inset ${
                            SEVERITY_BADGE[finding.severity] || SEVERITY_BADGE.low
                          }`}
                        >
                          {finding.severity}
                        </span>
                        <span className="font-mono text-xs font-semibold text-slate-900">
                          {finding.rule}
                        </span>
                      </div>
                      <span className="font-mono text-xs text-slate-600 bg-slate-100 px-2 py-0.5 rounded">
                        {finding.file_path}
                        {finding.line_number ? `:${finding.line_number}` : ''}
                      </span>
                    </div>

                    <p className="text-xs font-semibold text-slate-900">{finding.message}</p>

                    {finding.code_snippet && (
                      <pre className="rounded-lg bg-[#0A1022] px-3 py-2 font-mono text-[11px] text-rose-300 overflow-x-auto">
                        {finding.code_snippet}
                      </pre>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1 text-xs">
                      <div className="rounded-lg bg-slate-50 border border-slate-100 p-2.5">
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 block mb-0.5">
                          Why It Matters
                        </span>
                        <span className="text-slate-600">
                          {finding.explanation || finding.message}
                        </span>
                      </div>
                      <div className="rounded-lg bg-violet-50/50 border border-violet-100 p-2.5">
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-violet-700 block mb-0.5">
                          Recommended Fix
                        </span>
                        <span className="text-slate-700">
                          {finding.recommendation || 'Remediate finding and re-run Security Scan.'}
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        {/* Coverage Checklist & Sandbox Gate */}
        <div className="lg:col-span-4 space-y-4">
          <Card className="p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                7-Point Security Policy Checks
              </h3>
              <ShieldAlert className="h-4 w-4 text-violet-600" />
            </div>
            <div className="space-y-2">
              {(report?.checks_run?.length ? report.checks_run : CHECK_CATEGORIES).map((label) => (
                <div
                  key={label}
                  className="flex items-center gap-2 rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2 text-xs"
                >
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                  <span className="text-slate-700">{label}</span>
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-5 space-y-3">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-violet-600" />
              <h3 className="text-sm font-semibold text-slate-900">
                Pre-Sandbox Gate Rule
              </h3>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              IntegrateAI runs <code className="font-mono text-slate-800">scan_code_for_sandbox()</code> before
              spinning up any Docker container. Any <strong>Critical</strong> finding (hardcoded secret, disabled TLS verification, `eval()`, `subprocess`) automatically blocks sandbox execution and flags the integration for AI Debug remediation.
            </p>
            {sandboxBlocked && !isDemoPreview && (
              <Button variant="primary" size="sm" icon={Wrench} onClick={() => navigate('/debug')} className="w-full">
                Open AI Debug & Fix
              </Button>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

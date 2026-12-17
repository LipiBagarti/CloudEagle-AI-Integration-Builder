import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Wrench,
  Sparkles,
  CheckCircle2,
  XCircle,
  ArrowRight,
  GitBranch,
  FlaskConical,
  AlertTriangle,
  History,
  Check,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, Modal, SecurityAlert } from '../components/ui';

export function DebugFixPage() {
  const { activeProject, analyzeDebugFailures, applyDebugFix } = useIntegrations();
  const navigate = useNavigate();

  const [debugData, setDebugData] = useState(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isApplying, setIsApplying] = useState(false);
  const [debugError, setDebugError] = useState('');
  const [applySuccess, setApplySuccess] = useState('');
  const [confirmTarget, setConfirmTarget] = useState(null);
  const [selectedId, setSelectedId] = useState(null);

  const loadAnalysis = async () => {
    setDebugError('');
    setIsAnalyzing(true);
    try {
      const res = await analyzeDebugFailures(activeProject.id);
      setDebugData(res);
      setSelectedId(res?.suggestions?.[0]?.id || null);
    } catch (err) {
      setDebugError(err?.message || 'Failed to analyze integration failures.');
    } finally {
      setIsAnalyzing(false);
    }
  };

  useEffect(() => {
    loadAnalysis();
  }, [activeProject.id, activeProject.codeGeneration?.version]);

  const failedTests = (activeProject.sandbox?.tests || []).filter(
    (t) => t.status === 'failed' || t.status === 'blocked'
  );
  const suggestions = debugData?.suggestions || [];
  const activeSuggestion = suggestions.find((s) => s.id === selectedId) || suggestions[0];
  const versionHistory = activeProject.codeGeneration?.versionHistory || [];
  const isDemoGenerated = debugData?.is_demo_generated ?? true;

  const handleConfirmApply = async () => {
    if (!confirmTarget) return;
    setDebugError('');
    setApplySuccess('');
    setIsApplying(true);
    try {
      const res = await applyDebugFix(activeProject.id, confirmTarget, true);
      const nextVer = res?.newVersion || res?.new_version || 'updated version';
      setApplySuccess(
        `Applied patch to ${confirmTarget.target_file} (${nextVer}). Production state was NOT modified — rerun Sandbox Tests to verify.`
      );
      setConfirmTarget(null);
      await loadAnalysis();
    } catch (err) {
      setDebugError(err?.message || 'Failed to apply fix.');
    } finally {
      setIsApplying(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Debug & Fix"
        description={`Diagnose failing or blocked sandbox tests for ${activeProject.name || 'this integration'}, inspect before-and-after code diffs, and apply user-confirmed versioned patches.`}
        badge={
          <StatusBadge
            status={failedTests.length > 0 ? 'failed' : 'completed'}
            label={`${failedTests.length} Failing/Blocked · ${activeProject.codeGeneration?.version || 'v1.0'}`}
          />
        }
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              variant="outline"
              size="sm"
              icon={Sparkles}
              loading={isAnalyzing}
              onClick={loadAnalysis}
            >
              Re-Analyze Failures
            </Button>
            <Button
              variant="primary"
              size="md"
              icon={FlaskConical}
              onClick={() => navigate('/sandbox')}
            >
              Rerun Sandbox Tests
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        }
      />

      {/* Honest Demo Mode / Safeguard Notice */}
      <SecurityAlert
        tone={isDemoGenerated ? 'warning' : 'info'}
        title={
          isDemoGenerated
            ? 'Demo Mode — No Live AI API Connected (Demo-Generated Explanations & Fixes)'
            : debugData?.generation_label || 'Live AI Debugger Connected'
        }
      >
        {isDemoGenerated
          ? 'Explanations and suggested diffs below are generated deterministically by the local diagnostic rule engine rather than a live LLM API. Applying a fix always increments a draft version and NEVER alters production deployment.'
          : 'Explanations and candidate diffs synthesized by configured LLM. User confirmation is mandatory and never touches production.'}
      </SecurityAlert>

      {debugError && (
        <SecurityAlert tone="danger" title="Debug Action Failed" onDismiss={() => setDebugError('')}>
          {debugError}
        </SecurityAlert>
      )}

      {applySuccess && (
        <SecurityAlert
          tone="success"
          title="Confirmed Patch Applied"
          action={
            <Button variant="primary" size="xs" icon={FlaskConical} onClick={() => navigate('/sandbox')}>
              Rerun Tests Now
            </Button>
          }
          onDismiss={() => setApplySuccess('')}
        >
          {applySuccess}
        </SecurityAlert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Failing Tests & Version History */}
        <div className="lg:col-span-4 space-y-5">
          <Card className="p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">
                Failed / Blocked Tests ({failedTests.length})
              </h2>
              <StatusBadge status={failedTests.length > 0 ? 'failed' : 'passed'} />
            </div>

            {failedTests.length === 0 ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 text-xs text-emerald-900 space-y-1.5">
                <div className="flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  No active sandbox failures detected
                </div>
                <p className="text-emerald-800">
                  To test AI Debug &amp; Fix, select an integration with a failing test (such as <strong>HubSpot CRM</strong>) or simulate a 401/429 failure in Sandbox Testing.
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {failedTests.map((t) => (
                  <div
                    key={t.id}
                    className="rounded-xl border border-rose-200 bg-rose-50/50 p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 font-semibold text-rose-950">
                        <XCircle className="h-3.5 w-3.5 text-rose-600 shrink-0" />
                        {t.name}
                      </span>
                      <StatusBadge status={t.status} />
                    </div>
                    <p className="text-rose-900/90">{t.summary}</p>
                    <p className="font-mono text-[10px] text-rose-700 truncate">{t.trace}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-violet-600" />
                <h3 className="text-sm font-semibold text-slate-900">Code Version History</h3>
              </div>
              <span className="font-mono text-xs text-violet-700 font-semibold">
                {activeProject.codeGeneration?.version || 'v1.0'}
              </span>
            </div>

            {versionHistory.length === 0 ? (
              <p className="text-xs text-slate-500">
                Current version: <span className="font-mono">{activeProject.codeGeneration?.version || 'v1.0'}</span>
              </p>
            ) : (
              <div className="space-y-2 max-h-[240px] overflow-y-auto">
                {versionHistory.map((ver, idx) => (
                  <div
                    key={`${ver.version}-${idx}`}
                    className="rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 font-mono font-semibold text-slate-900">
                        <GitBranch className="h-3 w-3 text-violet-600" />
                        {ver.version}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {ver.generated_at}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600">{ver.summary}</p>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        {/* Right: Suggested Patches & Diff Viewer */}
        <div className="lg:col-span-8 space-y-4">
          {suggestions.length === 0 ? (
            <Card className="p-10 text-center space-y-2">
              <Wrench className="h-8 w-8 text-slate-400 mx-auto" />
              <h3 className="text-sm font-semibold text-slate-900">
                No automated code fixes queued
              </h3>
              <p className="text-xs text-slate-500 max-w-md mx-auto">
                All static security checks and sandbox tests for this integration currently have no remediable failures. Run a failure simulation in Sandbox Testing or inspect HubSpot CRM to see AI debugging in action.
              </p>
            </Card>
          ) : (
            <>
              {/* Selector Tabs for multiple suggestions */}
              <div className="flex flex-wrap gap-2">
                {suggestions.map((sug) => (
                  <button
                    key={sug.id}
                    type="button"
                    onClick={() => setSelectedId(sug.id)}
                    className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-medium transition cursor-pointer ${
                      activeSuggestion?.id === sug.id
                        ? 'border-violet-500 bg-violet-50 text-violet-900 font-semibold ring-2 ring-violet-500/15'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    <Wrench className="h-3.5 w-3.5 text-violet-600" />
                    <span>{sug.test_name}</span>
                    <span className="font-mono text-[10px] bg-white/80 px-1.5 py-0.5 rounded border border-slate-200">
                      {sug.confidence}
                    </span>
                  </button>
                ))}
              </div>

              {activeSuggestion && (
                <Card className="p-6 space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-semibold text-slate-900">
                          {activeSuggestion.test_name}
                        </h3>
                        <span className="rounded bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 ring-1 ring-amber-200 uppercase">
                          {activeSuggestion.severity}
                        </span>
                        <span className="font-mono text-xs text-slate-500">
                          Target: {activeSuggestion.target_file}
                        </span>
                      </div>
                      <p className="text-xs font-medium text-slate-700">
                        Root Cause: {activeSuggestion.root_cause}
                      </p>
                    </div>

                    <Button
                      variant="primary"
                      size="md"
                      icon={Check}
                      onClick={() => setConfirmTarget(activeSuggestion)}
                    >
                      Apply Fix
                    </Button>
                  </div>

                  <SecurityAlert tone="info" title="Diagnostic Explanation">
                    {activeSuggestion.explanation}
                  </SecurityAlert>

                  {/* Unified Diff */}
                  <div className="space-y-1.5">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Suggested Unified Diff
                    </span>
                    <pre className="rounded-xl bg-[#0A1022] p-4 font-mono text-xs leading-relaxed overflow-x-auto max-h-[260px]">
                      {activeSuggestion.unified_diff.split('\n').map((line, idx) => (
                        <div
                          key={idx}
                          className={
                            line.startsWith('+') && !line.startsWith('+++')
                              ? 'text-emerald-400 bg-emerald-950/30 px-1'
                              : line.startsWith('-') && !line.startsWith('---')
                              ? 'text-rose-400 bg-rose-950/30 px-1'
                              : line.startsWith('@@')
                              ? 'text-violet-300'
                              : 'text-slate-300'
                          }
                        >
                          {line}
                        </div>
                      ))}
                    </pre>
                  </div>

                  {/* Before vs After Code Comparison */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-rose-700 block mb-1.5">
                        Before ({activeProject.codeGeneration?.version || 'v1.0'})
                      </span>
                      <pre className="rounded-xl border border-rose-200 bg-rose-50/40 p-3 font-mono text-[11px] text-slate-800 overflow-x-auto max-h-[260px]">
                        {activeSuggestion.original_code}
                      </pre>
                    </div>
                    <div>
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700 block mb-1.5">
                        After (Proposed Patch)
                      </span>
                      <pre className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3 font-mono text-[11px] text-slate-800 overflow-x-auto max-h-[260px]">
                        {activeSuggestion.suggested_code}
                      </pre>
                    </div>
                  </div>
                </Card>
              )}
            </>
          )}
        </div>
      </div>

      {/* Explicit Confirmation Modal */}
      <Modal
        open={Boolean(confirmTarget)}
        onClose={() => !isApplying && setConfirmTarget(null)}
        title="Confirm Versioned Code Fix"
        subtitle={`Patch ${confirmTarget?.target_file || ''} and create a new connector version`}
        footer={
          <>
            <Button
              variant="outline"
              size="sm"
              disabled={isApplying}
              onClick={() => setConfirmTarget(null)}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              icon={Check}
              loading={isApplying}
              onClick={handleConfirmApply}
            >
              Confirm &amp; Apply Patch
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-xs text-slate-600 leading-relaxed">
          <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-amber-900">
            <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              Applying this patch saves a <strong>new minor version</strong>, resets human approval, and keeps <strong>live production untouched</strong> until you re-run Security Scan, Sandbox Testing, and Production Approval.
            </div>
          </div>
          <p>
            Target file: <span className="font-mono font-semibold text-slate-900">{confirmTarget?.target_file}</span>
          </p>
        </div>
      </Modal>
    </div>
  );
}

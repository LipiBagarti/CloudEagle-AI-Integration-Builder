import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Rocket,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Lock,
  Loader2,
  FlaskConical,
  ExternalLink,
  CheckSquare,
  FileText,
  ThumbsUp,
  ThumbsDown,
  MessageSquareWarning,
} from 'lucide-react';
import { useIntegrations } from '../context/IntegrationContext';
import { PageHeader } from '../components/PageHeader';
import { StatusBadge } from '../components/StatusBadge';
import { Button, Card, Modal, SecurityAlert, TextInput } from '../components/ui';

const DEPLOY_STAGES = [
  'Packaging verified connector artifact & checksum...',
  'Provisioning encrypted OAuth secret vault...',
  'Registering CloudEagle sync schedule & webhook...',
  'Running production readiness health probe...',
];

export function DeploymentPage() {
  const { activeProject, submitApprovalDecision, deployIntegration } = useIntegrations();
  const navigate = useNavigate();

  const [reviewerName, setReviewerName] = useState(
    activeProject.deployment?.approvedBy || 'Priya Sharma (Platform Lead)'
  );
  const [reviewerComments, setReviewerComments] = useState(
    activeProject.deployment?.reviewerComments || ''
  );
  const [isReviewing, setIsReviewing] = useState(false);
  const [isDeploying, setIsDeploying] = useState(false);
  const [stageIdx, setStageIdx] = useState(0);
  const [actionError, setActionError] = useState('');
  const [actionMessage, setActionMessage] = useState('');
  const [manifestOpen, setManifestOpen] = useState(false);

  useEffect(() => {
    setReviewerName(activeProject.deployment?.approvedBy || 'Priya Sharma (Platform Lead)');
    setReviewerComments(activeProject.deployment?.reviewerComments || '');
    setActionError('');
    setActionMessage('');
    setIsDeploying(false);
    setIsReviewing(false);
  }, [activeProject.id]);

  const tests = activeProject.sandbox?.tests || [];
  const sbxStatus = activeProject.sandbox?.sandboxStatus || 'ready';
  const passedCount = tests.filter((t) => t.status === 'passed').length;
  const allTestsPassed =
    !['unavailable', 'security_blocked', 'unsupported_runtime', 'timeout', 'execution_error'].includes(sbxStatus) &&
    tests.length > 0 &&
    passedCount === tests.length;

  const scanReport = activeProject.codeGeneration?.validation || null;
  const criticalFindings = (scanReport?.security_findings || []).filter(
    (f) => f.severity === 'critical'
  ).length;
  const highFindings = (scanReport?.security_findings || []).filter(
    (f) => f.severity === 'high'
  ).length;
  const securityScore = scanReport?.security_score ?? 100;
  const securityGrade = scanReport?.grade || 'A';
  const securityOk = !scanReport?.sandbox_blocked && criticalFindings === 0;

  const gatesSatisfied = allTestsPassed && securityOk;
  const humanApproved = Boolean(activeProject.deployment?.humanApproved);
  const approvalDecision =
    activeProject.deployment?.approvalDecision || (humanApproved ? 'approved' : 'pending');
  const isDeployed = activeProject.status === 'deployed';
  const canApprove = gatesSatisfied && !isReviewing && Boolean(reviewerName.trim());
  const canDeploy =
    gatesSatisfied &&
    humanApproved &&
    approvalDecision === 'approved' &&
    !isDeploying &&
    !isReviewing;

  const features = activeProject.config?.features || {};
  const enabledFeatureCount = Object.values(features).filter(Boolean).length;

  const readinessChecks = [
    {
      label: `Security Scan (Score ${securityScore}/100, Grade ${securityGrade})`,
      passed: securityOk,
      detail: securityOk
        ? `0 critical issues (${highFindings} high)`
        : `${criticalFindings} critical issue(s) must be resolved in Security Scan`,
    },
    {
      label: `Sandbox Verification Suite (${passedCount}/${tests.length} Passed)`,
      passed: allTestsPassed,
      detail: allTestsPassed
        ? `Verified ${activeProject.sandbox?.lastRunAt || 'recently'}`
        : `${passedCount}/${tests.length} checks passed — all mandatory sandbox tests must pass`,
    },
    {
      label: 'Rate-Limit & Backoff Guardrails',
      passed: Boolean(features.errorHandling),
      detail: features.errorHandling
        ? `Exponential backoff active (max ${activeProject.config?.maxRetries || 4} retries)`
        : 'Error Handling disabled in Configure Integration',
    },
    {
      label: 'Least-Privilege Authentication Scopes',
      passed: Boolean(features.authSetup),
      detail: features.authSetup ? 'Read-only token rotation enforced' : 'Authentication Setup disabled',
    },
    {
      label: 'Human Engineer Sign-Off',
      passed: humanApproved && approvalDecision === 'approved',
      detail:
        humanApproved && approvalDecision === 'approved'
          ? `Approved by ${activeProject.deployment?.approvedBy}`
          : approvalDecision === 'rejected'
          ? 'Rejected by reviewer'
          : approvalDecision === 'changes_requested'
          ? 'Reviewer requested changes before release'
          : 'Ready for Approval — click Approve once checks pass',
    },
  ];

  const readinessStatus = isDeployed
    ? 'deployed'
    : approvalDecision === 'rejected'
    ? 'rejected'
    : approvalDecision === 'changes_requested'
    ? 'changes_requested'
    : !gatesSatisfied
    ? 'blocked'
    : approvalDecision === 'approved' && humanApproved
    ? 'approved'
    : 'awaiting_approval';

  const handleDecision = async (decision) => {
    setActionError('');
    setActionMessage('');
    if (!reviewerName.trim()) {
      setActionError('Reviewer Name is required before submitting a review decision.');
      return;
    }
    setIsReviewing(true);
    try {
      await submitApprovalDecision(activeProject.id, {
        decision,
        approvedBy: reviewerName.trim(),
        reviewerComments: reviewerComments.trim(),
      });
      if (decision === 'approved') {
        setActionMessage(
          'Integration approved by human reviewer. Status is now Approved — click Deploy to Production when ready (auto-deploy is disabled).'
        );
      } else if (decision === 'rejected') {
        setActionMessage('Release rejected and logged in the workspace Audit Logs.');
      } else {
        setActionMessage('Changes requested; human approval reset until updates pass re-verification.');
      }
    } catch (err) {
      setActionError(err?.message || 'Failed to record approval decision.');
    } finally {
      setIsReviewing(false);
    }
  };

  const handleDeploy = async () => {
    if (!canDeploy) return;
    setActionError('');
    setActionMessage('');
    setIsDeploying(true);
    setStageIdx(0);

    try {
      for (let i = 0; i < DEPLOY_STAGES.length; i++) {
        setStageIdx(i);
        await new Promise((r) => setTimeout(r, 300));
      }
      await deployIntegration(activeProject.id);
      setActionMessage('Connector manually deployed and registered for production sync.');
    } catch (err) {
      setActionError(err?.message || 'Deployment failed safeguard checks.');
    } finally {
      setIsDeploying(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Production Approval"
        description={`Review security scan score, isolated sandbox results, configuration summary, and explicit human review sign-off for ${
          activeProject.name || 'this integration'
        }.`}
        badge={<StatusBadge status={readinessStatus} />}
        actions={
          <Button
            variant="outline"
            size="sm"
            icon={FileText}
            onClick={() => setManifestOpen(true)}
          >
            Release Manifest
          </Button>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Column: Security Summary, Sandbox Report & Readiness */}
        <div className="lg:col-span-7 space-y-6">
          {/* Overall Security Scan Summary */}
          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div className="flex items-center gap-2.5">
                <ShieldAlert className="h-5 w-5 text-violet-600" />
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    Security Scan Results
                  </h2>
                  <p className="text-xs text-slate-500">
                    Code Version {activeProject.codeGeneration?.version || 'v1.0'} · Score {securityScore}/100 (Grade {securityGrade})
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge
                  status={securityOk ? 'passed' : 'security_blocked'}
                  label={securityOk ? `Passed (${securityScore}/100)` : `${criticalFindings} Critical Blocked`}
                />
                <Button variant="outline" size="xs" onClick={() => navigate('/security')}>
                  Open Scan
                </Button>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <span className="text-[10px] font-semibold uppercase text-slate-500">Critical</span>
                <p className={`mt-0.5 text-lg font-bold tabular-nums ${criticalFindings > 0 ? 'text-rose-600' : 'text-slate-900'}`}>
                  {criticalFindings}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <span className="text-[10px] font-semibold uppercase text-slate-500">High</span>
                <p className={`mt-0.5 text-lg font-bold tabular-nums ${highFindings > 0 ? 'text-amber-600' : 'text-slate-900'}`}>
                  {highFindings}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <span className="text-[10px] font-semibold uppercase text-slate-500">Files Checked</span>
                <p className="mt-0.5 text-lg font-bold text-slate-900 tabular-nums">
                  {scanReport?.files_checked ?? activeProject.files?.length ?? 0}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                <span className="text-[10px] font-semibold uppercase text-slate-500">Config Modules</span>
                <p className="mt-0.5 text-lg font-bold text-slate-900 tabular-nums">
                  {enabledFeatureCount}/6
                </p>
              </div>
            </div>
          </Card>

          {/* Sandbox Test Report */}
          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Sandbox Test Results ({passedCount}/{tests.length})
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Environment: {activeProject.sandbox?.environment || 'Isolated Docker Sandbox'} · Last run:{' '}
                  {activeProject.sandbox?.lastRunAt || 'Not executed yet'}
                </p>
              </div>
              <Button
                variant="outline"
                size="xs"
                icon={FlaskConical}
                onClick={() => navigate('/sandbox')}
              >
                Open Sandbox
              </Button>
            </div>

            {!gatesSatisfied && (
              <div className="mb-4">
                <SecurityAlert tone="danger" title="Approval & Deployment Blocked by Safety Gate">
                  {!securityOk
                    ? `${criticalFindings} critical security finding(s) must be resolved before human approval or deployment.`
                    : sbxStatus === 'unavailable'
                    ? activeProject.sandbox?.unavailableReason ||
                      'Isolated Docker sandbox was unavailable. All mandatory sandbox tests must pass before approval.'
                    : `All ${tests.length} sandbox tests must pass before approval. Currently ${passedCount}/${tests.length} passed.`}
                </SecurityAlert>
              </div>
            )}

            <div className="divide-y divide-slate-100 rounded-xl border border-slate-200 overflow-hidden">
              {tests.map((test) => (
                <div
                  key={test.id}
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-2.5 bg-white"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    {test.status === 'passed' ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 mt-0.5" />
                    ) : test.status === 'failed' || test.status === 'blocked' ? (
                      <XCircle className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 shrink-0 text-amber-500 mt-0.5" />
                    )}
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-900">{test.name}</p>
                      <p className="text-xs text-slate-500 truncate max-w-md">{test.summary}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5 shrink-0">
                    <span className="font-mono text-[11px] tabular-nums text-slate-500">
                      {test.durationMs ? `${test.durationMs}ms` : '—'}
                    </span>
                    <StatusBadge status={test.status} />
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-6">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-violet-600" />
                <h2 className="text-base font-semibold text-slate-900">
                  Production Readiness Checklist
                </h2>
              </div>
              <StatusBadge status={readinessStatus} />
            </div>

            <div className="space-y-2.5">
              {readinessChecks.map((check) => (
                <div
                  key={check.label}
                  className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs ${
                    check.passed
                      ? 'border-emerald-200/80 bg-emerald-50/40'
                      : 'border-slate-200 bg-slate-50/70'
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    {check.passed ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    ) : (
                      <Lock className="h-4 w-4 shrink-0 text-slate-400" />
                    )}
                    <div>
                      <p className="font-semibold text-slate-900">{check.label}</p>
                      <p className="text-slate-500">{check.detail}</p>
                    </div>
                  </div>
                  <span
                    className={`font-semibold ${
                      check.passed ? 'text-emerald-700' : 'text-slate-500'
                    }`}
                  >
                    {check.passed ? 'Verified' : 'Pending'}
                  </span>
                </div>
              ))}
            </div>
          </Card>
        </div>

        {/* Right Column: Configuration Summary, Human Review Actions & Manual Deploy */}
        <div className="lg:col-span-5 space-y-6">
          <Card className="p-6 space-y-5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Human Approval Workflow
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Explicit review sign-off is required. Approving never auto-deploys.
                </p>
              </div>
              <StatusBadge status={readinessStatus} />
            </div>

            {/* Configuration & Version Summary */}
            <div className="rounded-xl bg-[#0A1022] p-4 text-white space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-400">Connector &amp; Version</span>
                <span className="font-mono font-semibold text-violet-300">
                  {activeProject.name} ({activeProject.codeGeneration?.version || 'v1.0'})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Runtime &amp; Model</span>
                <span className="font-mono">
                  {activeProject.config?.language} · {activeProject.config?.aiModel}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Retry &amp; Page Bounds</span>
                <span className="font-mono">
                  retries={activeProject.config?.maxRetries} · page_size={activeProject.config?.pageSize}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Sync Schedule &amp; Cluster</span>
                <span>
                  {activeProject.config?.syncInterval} · {activeProject.deployment?.environment || 'us-east-1-prod'}
                </span>
              </div>
            </div>

            <TextInput
              id="approver-name"
              label="Reviewer Name"
              type="text"
              value={reviewerName}
              onChange={(e) => setReviewerName(e.target.value)}
              placeholder="Engineer or Admin name"
            />

            <div>
              <label
                htmlFor="reviewer-comments"
                className="block text-xs font-semibold text-slate-700 mb-1.5"
              >
                Reviewer Comments
              </label>
              <textarea
                id="reviewer-comments"
                rows={3}
                value={reviewerComments}
                onChange={(e) => setReviewerComments(e.target.value)}
                placeholder="Document verification notes, change requests, or security sign-off context..."
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-violet-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-violet-500/15"
              />
            </div>

            {/* 3 Review Decision Buttons */}
            <div className="grid grid-cols-3 gap-2">
              <Button
                variant="navy"
                size="sm"
                icon={ThumbsUp}
                loading={isReviewing}
                disabled={!canApprove}
                onClick={() => handleDecision('approved')}
                title={
                  gatesSatisfied
                    ? 'Record human approval without auto-deploying'
                    : 'Blocked until all sandbox tests and security checks pass'
                }
              >
                Approve
              </Button>
              <Button
                variant="outline"
                size="sm"
                icon={MessageSquareWarning}
                loading={isReviewing}
                disabled={isReviewing}
                onClick={() => handleDecision('changes_requested')}
              >
                Changes
              </Button>
              <Button
                variant="danger"
                size="sm"
                icon={ThumbsDown}
                loading={isReviewing}
                disabled={isReviewing}
                onClick={() => handleDecision('rejected')}
              >
                Reject
              </Button>
            </div>

            {actionError && (
              <SecurityAlert tone="danger" title="Review / Deployment Blocked" onDismiss={() => setActionError('')}>
                {actionError}
              </SecurityAlert>
            )}

            {actionMessage && (
              <SecurityAlert tone="info" title="Review Status Updated" onDismiss={() => setActionMessage('')}>
                {actionMessage}
              </SecurityAlert>
            )}

            {isDeploying && (
              <div className="rounded-xl border border-violet-200 bg-violet-50/70 p-4 space-y-2">
                {DEPLOY_STAGES.map((stage, idx) => (
                  <div key={stage} className="flex items-center gap-2 text-xs">
                    {idx < stageIdx ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                    ) : idx === stageIdx ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-600 shrink-0" />
                    ) : (
                      <span className="h-3.5 w-3.5 rounded-full border border-slate-300 shrink-0" />
                    )}
                    <span
                      className={
                        idx <= stageIdx ? 'font-medium text-slate-900' : 'text-slate-400'
                      }
                    >
                      {stage}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="border-t border-slate-200 pt-4 space-y-2">
              <Button
                variant="primary"
                size="lg"
                icon={isDeployed ? CheckSquare : Rocket}
                loading={isDeploying}
                disabled={!canDeploy}
                onClick={handleDeploy}
                className="w-full"
              >
                {isDeploying
                  ? 'Deploying to Production...'
                  : isDeployed
                  ? 'Redeploy Approved Release'
                  : 'Deploy to Production'}
              </Button>

              {!canDeploy && !isDeploying && (
                <p className="text-center text-xs text-slate-500">
                  {!gatesSatisfied
                    ? 'Pass Security Scan and all Sandbox Tests first.'
                    : approvalDecision !== 'approved'
                    ? 'Explicitly click Approve above to unlock manual deployment.'
                    : ''}
                </p>
              )}
            </div>
          </Card>

          {isDeployed ? (
            <SecurityAlert
              tone="success"
              title="Deployed (Manual Release Triggered)"
              action={
                <Button variant="outline" size="xs" icon={ExternalLink} onClick={() => navigate('/monitoring')}>
                  Monitoring
                </Button>
              }
            >
              <p>Deployed at {activeProject.deployment?.deployedAt} by {activeProject.deployment?.approvedBy}</p>
              <div className="mt-2 rounded-lg bg-white/90 border border-emerald-200 px-2.5 py-1.5 font-mono text-[11px] text-slate-700 break-all">
                Webhook: {activeProject.deployment?.webhookEndpoint}
              </div>
            </SecurityAlert>
          ) : (
            <SecurityAlert
              tone="info"
              title={
                approvalDecision === 'approved'
                  ? 'Status: Approved — Pending Manual Production Deploy'
                  : `Status: ${
                      readinessStatus === 'awaiting_approval'
                        ? 'Ready for Approval'
                        : readinessStatus.replace('_', ' ').toUpperCase()
                    }`
              }
            >
              No automatic production deployment will occur until a human clicks <strong>Approve</strong> and then manually triggers <strong>Deploy to Production</strong>.
            </SecurityAlert>
          )}
        </div>
      </div>

      {/* Release Manifest Modal */}
      <Modal
        open={manifestOpen}
        onClose={() => setManifestOpen(false)}
        title={`${activeProject.name} — Production Release Manifest`}
        subtitle="Audit metadata and active security guardrails for release review"
        footer={
          <Button variant="primary" size="sm" onClick={() => setManifestOpen(false)}>
            Done
          </Button>
        }
      >
        <div className="space-y-3 text-xs">
          <div className="rounded-xl bg-[#0A1022] p-4 font-mono text-slate-200 space-y-1.5">
            <div>integration_id: {activeProject.id}</div>
            <div>application: {activeProject.name}</div>
            <div>version: {activeProject.codeGeneration?.version || 'v1.0'}</div>
            <div>security_score: {securityScore}/100 ({securityGrade})</div>
            <div>sandbox_passed: {String(allTestsPassed)} ({passedCount}/{tests.length})</div>
            <div>approval_decision: {approvalDecision}</div>
            <div>human_approved: {String(humanApproved)}</div>
            <div>approver: {activeProject.deployment?.approvedBy || 'Unassigned'}</div>
            <div>deployed: {String(isDeployed)}</div>
            <div>target_cluster: {activeProject.deployment?.environment || 'us-east-1-prod'}</div>
          </div>
        </div>
      </Modal>
    </div>
  );
}

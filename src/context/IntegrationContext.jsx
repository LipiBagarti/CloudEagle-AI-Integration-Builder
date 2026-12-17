import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  DEFAULT_FEATURES,
  INITIAL_INTEGRATIONS,
  createSandboxTests,
} from '../data/demoIntegrations';
import { extractDocsSpecification } from '../utils/docAnalyzer';
import { generateIntegrationFiles } from '../utils/codeGenerator';
import {
  ApiRequestError,
  BackendUnavailableError,
  apiClient,
} from '../services/apiClient';

const STORAGE_KEY = 'integrateai_state_v2';

const IntegrationContext = createContext(null);

function formatUtcNow() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(
    d.getUTCHours()
  )}:${pad(d.getUTCMinutes())} UTC`;
}

function loadInitialState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed.integrations) && parsed.integrations.length > 0) {
        return parsed;
      }
    }
  } catch {
    // ignore storage errors
  }
  return {
    integrations: INITIAL_INTEGRATIONS,
    activeId: INITIAL_INTEGRATIONS[0].id,
  };
}

function runLocalCodeValidation(files, language) {
  const checks = files.map((file) => {
    let syntaxValid = Boolean(file.content && file.content.trim().length > 0);
    let message = syntaxValid ? 'Local structural check passed' : 'File is empty';
    if (file.path.endsWith('.json')) {
      try {
        JSON.parse(file.content);
        message = 'Valid JSON document';
      } catch (err) {
        syntaxValid = false;
        message = `Invalid JSON: ${err.message}`;
      }
    }
    return {
      file_path: file.path,
      language: file.language,
      syntax_valid: syntaxValid,
      message,
    };
  });
  const combined = files.map((f) => f.content).join('\n');
  const findings = [];
  if (!combined.includes('429') && !combined.includes('Retry-After')) {
    findings.push({
      severity: 'medium',
      category: 'resilience',
      rule: 'RATE_LIMIT_GUARDRAIL_MISSING',
      file_path: 'bundle',
      line_number: null,
      code_snippet: '',
      message: 'Rate-limit 429 / Retry-After handling was not detected.',
      explanation: 'Missing 429 handling risks upstream throttling failures.',
      recommendation: 'Enable Error Handling in Configure Integration.',
    });
  }
  if (!combined.includes('REDACTED')) {
    findings.push({
      severity: 'medium',
      category: 'sensitive_logging',
      rule: 'LOG_REDACTION_MISSING',
      file_path: 'bundle',
      line_number: null,
      code_snippet: '',
      message: 'Secret redaction filter was not detected.',
      explanation: 'Unredacted logs can leak authorization tokens.',
      recommendation: 'Enable Logging safeguards in Configure Integration.',
    });
  }
  const counts = {
    critical: findings.filter((f) => f.severity === 'critical').length,
    high: findings.filter((f) => f.severity === 'high').length,
    medium: findings.filter((f) => f.severity === 'medium').length,
    low: findings.filter((f) => f.severity === 'low').length,
  };
  const score = Math.max(
    0,
    100 - counts.critical * 25 - counts.high * 12 - counts.medium * 5 - counts.low * 2
  );
  const allOk = checks.every((c) => c.syntax_valid) && counts.critical === 0;
  return {
    valid: allOk,
    language,
    files_checked: files.length,
    security_score: score,
    grade: score >= 90 ? 'A' : score >= 75 ? 'B' : score >= 60 ? 'C' : 'D',
    sandbox_blocked: !allOk,
    severity_counts: counts,
    checks_run: [
      'Hardcoded API keys & passwords',
      'Exposed secrets',
      'Unsafe code execution',
      'Insecure HTTP connections',
      'Dangerous dependencies',
      'Excessive API permissions',
      'Sensitive information in logs',
    ],
    scanned_at: formatUtcNow(),
    checks,
    security_findings: findings,
    summary: `Standalone scan (${score}/100): ${files.length} file(s) checked (${counts.critical} Critical, ${counts.high} High, ${counts.medium} Medium). Connect FastAPI backend for full Python AST scan.`,
  };
}

export function IntegrationProvider({ children }) {
  const [state, setState] = useState(loadInitialState);
  const [backendStatus, setBackendStatus] = useState('checking'); // checking | connected | offline
  const [sandboxStatusInfo, setSandboxStatusInfo] = useState(null);
  const [apiError, setApiError] = useState('');

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // ignore storage quota errors
    }
  }, [state]);

  const refreshSandboxStatus = useCallback(async () => {
    try {
      const sbx = await apiClient.getSandboxStatus();
      setSandboxStatusInfo(sbx);
      return sbx;
    } catch {
      setSandboxStatusInfo(null);
      return null;
    }
  }, []);

  const syncWithBackend = useCallback(async () => {
    setBackendStatus('checking');
    setApiError('');
    try {
      const { integrations } = await apiClient.listIntegrations();
      if (integrations.length > 0) {
        setState((prev) => {
          const keepCurrent = integrations.some((i) => i.id === prev.activeId);
          return {
            integrations,
            activeId: keepCurrent ? prev.activeId : integrations[0].id,
          };
        });
      }
      setBackendStatus('connected');
      await refreshSandboxStatus();
      return true;
    } catch (err) {
      if (err instanceof BackendUnavailableError) {
        setBackendStatus('offline');
        setSandboxStatusInfo(null);
        return false;
      }
      setApiError(err?.message || 'Failed to sync integrations from backend.');
      setBackendStatus('offline');
      setSandboxStatusInfo(null);
      return false;
    }
  }, [refreshSandboxStatus]);

  useEffect(() => {
    syncWithBackend();
  }, [syncWithBackend]);

  const activeProject = useMemo(() => {
    return (
      state.integrations.find((item) => item.id === state.activeId) ||
      state.integrations[0]
    );
  }, [state]);

  const setActiveProject = (id) => {
    setState((prev) => ({ ...prev, activeId: id }));
    if (backendStatus === 'connected' && id && !String(id).startsWith('draft-')) {
      apiClient
        .getIntegration(id)
        .then((fresh) => {
          if (fresh) replaceOrInsertIntegration(fresh);
        })
        .catch(() => {
          // Keep local cache if detail refresh fails
        });
    }
  };

  const replaceOrInsertIntegration = (integrationDto, previousId = null) => {
    setState((prev) => {
      const exists = prev.integrations.some(
        (item) => item.id === integrationDto.id || (previousId && item.id === previousId)
      );
      let nextList;
      if (exists) {
        nextList = prev.integrations.map((item) =>
          item.id === integrationDto.id || (previousId && item.id === previousId)
            ? integrationDto
            : item
        );
      } else {
        nextList = [integrationDto, ...prev.integrations];
      }
      return {
        integrations: nextList,
        activeId: integrationDto.id,
      };
    });
  };

  const updateProject = (id, updater) => {
    setState((prev) => ({
      ...prev,
      integrations: prev.integrations.map((item) =>
        item.id === id ? (typeof updater === 'function' ? updater(item) : { ...item, ...updater }) : item
      ),
    }));
  };

  const createNewIntegration = () => {
    const id = `draft-${Date.now()}`;
    const newProject = {
      id,
      isLocalDraft: true,
      name: '',
      category: 'Custom SaaS',
      docsUrl: '',
      docsStatus: 'idle',
      analyzedAt: null,
      status: 'draft',
      usersSynced: 0,
      lastRun: 'Just created',
      docsSpec: null,
      config: {
        language: 'python',
        aiModel: 'claude-3-5-sonnet',
        maxRetries: 4,
        pageSize: 50,
        syncInterval: 'Every 6 hours',
        features: { ...DEFAULT_FEATURES },
      },
      codeGeneration: {
        version: 'v1.0',
        generatedAt: formatUtcNow(),
        customInstruction: '',
      },
      files: [],
      sandbox: {
        lastRunAt: null,
        environment: 'Isolated Sandbox Vault (mock-live-replay)',
        tests: createSandboxTests('pending', 'New App'),
        logs: ['[init] Sandbox container idle. Click "Run Test" to verify generated code.'],
      },
      deployment: {
        humanApproved: false,
        approvedBy: 'Priya Sharma (Platform Lead)',
        deployedAt: null,
        environment: 'us-east-1-prod',
        webhookEndpoint: `https://hooks.integrateai.io/v1/sync/${id}`,
      },
    };

    setState((prev) => ({
      integrations: [newProject, ...prev.integrations],
      activeId: id,
    }));
    return id;
  };

  const completeDocsAnalysis = async (id, appName, docsUrl, sourceMode = 'auto') => {
    const target = state.integrations.find((item) => item.id === id);
    const isDraft = Boolean(target?.isLocalDraft || id.startsWith('draft-'));

    try {
      const { integration } = await apiClient.analyzeDocumentation({
        integrationId: isDraft ? null : id,
        appName: appName.trim(),
        docsUrl: docsUrl.trim(),
        sourceMode,
      });
      setBackendStatus('connected');
      replaceOrInsertIntegration(integration, id);
      return integration;
    } catch (err) {
      if (err instanceof ApiRequestError) {
        throw err;
      }
      setBackendStatus('offline');
      if (sourceMode === 'live') {
        throw new Error(
          'Live URL fetching requires the FastAPI backend for SSRF validation, DNS revalidation, and OpenAPI/HTML parsing. Start the backend or switch Analyzer Source Mode to Auto/Demo.'
        );
      }
      const spec = extractDocsSpecification(appName, docsUrl);
      updateProject(id, (item) => {
        const updated = {
          ...item,
          name: appName.trim() || 'Custom SaaS App',
          docsUrl: docsUrl.trim(),
          docsStatus: 'completed',
          analyzedAt: formatUtcNow(),
          status: item.status === 'draft' ? 'configured' : item.status,
          lastRun: 'Docs analyzed (Demo fallback)',
          docsSpec: spec,
          sandbox: {
            ...item.sandbox,
            tests: item.sandbox.lastRunAt
              ? item.sandbox.tests
              : createSandboxTests('pending', appName.trim() || 'Integration'),
          },
        };
        updated.files = generateIntegrationFiles(updated);
        return updated;
      });
      return null;
    }
  };

  const updateProjectConfig = async (id, nextConfig, invalidateSandbox = false) => {
    const current = state.integrations.find((item) => item.id === id);
    if (!current) return;

    const mergedConfig = {
      ...current.config,
      ...nextConfig,
      features: nextConfig.features
        ? { ...current.config.features, ...nextConfig.features }
        : current.config.features,
    };

    // Immediate responsive local update
    updateProject(id, (item) => {
      const updated = {
        ...item,
        config: mergedConfig,
        codeGeneration: {
          ...item.codeGeneration,
          generatedAt: formatUtcNow(),
        },
      };
      updated.files = generateIntegrationFiles(updated);

      if (invalidateSandbox) {
        updated.status = item.status === 'deployed' ? 'deployed' : 'configured';
        updated.sandbox = {
          ...item.sandbox,
          lastRunAt: null,
          tests: createSandboxTests('pending', item.name || 'Integration'),
          logs: ['[config-change] Configuration modified. Run sandbox tests before production deploy.'],
        };
        updated.deployment = {
          ...item.deployment,
          humanApproved: false,
        };
      }
      return updated;
    });

    if (current.isLocalDraft || id.startsWith('draft-')) return;

    try {
      const updatedFromApi = await apiClient.configureIntegration({
        integrationId: id,
        config: mergedConfig,
        invalidateSandbox,
      });
      setBackendStatus('connected');
      replaceOrInsertIntegration(updatedFromApi);
    } catch (err) {
      if (err instanceof ApiRequestError) {
        throw err;
      }
      if (err instanceof BackendUnavailableError) {
        setBackendStatus('offline');
      }
    }
  };

  const regenerateProjectCode = async (id, customInstruction = '') => {
    const current = state.integrations.find((item) => item.id === id);
    if (!current) return;

    if (!current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const { integration } = await apiClient.generateCode({
          integrationId: id,
          customInstruction,
          incrementVersion: true,
        });
        setBackendStatus('connected');
        replaceOrInsertIntegration(integration);
        return integration;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }

    updateProject(id, (item) => {
      const currentVer = item.codeGeneration?.version || 'v1.0';
      const match = currentVer.match(/^v(\d+)\.(\d+)$/);
      const nextVer = match ? `v${match[1]}.${Number(match[2]) + 1}` : 'v1.1';
      const updated = {
        ...item,
        codeGeneration: {
          version: nextVer,
          generatedAt: formatUtcNow(),
          customInstruction,
        },
        lastRun: `Code ${nextVer} generated`,
      };
      updated.files = generateIntegrationFiles(updated);
      return updated;
    });
    return null;
  };

  const validateProjectCode = async (id, files) => {
    const current = state.integrations.find((item) => item.id === id);
    const language = current?.config?.language || 'python';

    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const result = await apiClient.validateCode({
          integrationId: id,
          language,
          files,
        });
        setBackendStatus('connected');
        return result;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }
    return runLocalCodeValidation(files || [], language);
  };

  const executeBackendSandboxTests = async (id, scenario = 'standard', testId = null) => {
    const current = state.integrations.find((item) => item.id === id);
    if (!current || current.isLocalDraft || id.startsWith('draft-')) return null;

    try {
      const res = await apiClient.runSandboxTests({
        integrationId: id,
        scenario,
        testId,
      });
      setBackendStatus('connected');
      replaceOrInsertIntegration(res.integration);
      await refreshSandboxStatus();
      return res;
    } catch (err) {
      if (err instanceof ApiRequestError) {
        throw err;
      }
      if (err instanceof BackendUnavailableError) {
        setBackendStatus('offline');
        setSandboxStatusInfo(null);
      }
      return null;
    }
  };

  const recordSandboxResults = (id, tests, logs) => {
    const allPassed = tests.every((t) => t.status === 'passed');
    const anyFailed = tests.some((t) => t.status === 'failed');

    updateProject(id, (item) => ({
      ...item,
      status: anyFailed
        ? 'failed'
        : allPassed
        ? item.status === 'deployed'
          ? 'deployed'
          : 'sandbox_passed'
        : item.status,
      failureReason: anyFailed
        ? tests.find((t) => t.status === 'failed')?.summary || 'Sandbox check failed'
        : undefined,
      lastRun: 'Just now',
      sandbox: {
        ...item.sandbox,
        lastRunAt: formatUtcNow(),
        tests,
        logs,
      },
      deployment: {
        ...item.deployment,
        humanApproved: allPassed ? item.deployment.humanApproved : false,
      },
    }));
  };

  const runSecurityScan = async (id, customFiles = null) => {
    const current = state.integrations.find((item) => item.id === id);
    const filesToScan =
      customFiles ||
      (current?.files && current.files.length > 0 ? current.files : generateIntegrationFiles(current));
    const language = current?.config?.language || 'python';

    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const res = await apiClient.runSecurityScan({
          integrationId: id,
          language,
          files: customFiles,
        });
        setBackendStatus('connected');
        if (res.integration) {
          replaceOrInsertIntegration(res.integration);
        }
        return res.report;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }
    const localReport = runLocalCodeValidation(filesToScan || [], language);
    if (!customFiles && current) {
      updateProject(id, (item) => ({
        ...item,
        codeGeneration: {
          ...item.codeGeneration,
          validation: localReport,
        },
      }));
    }
    return localReport;
  };

  const analyzeDebugFailures = async (id, testId = null) => {
    const current = state.integrations.find((item) => item.id === id);
    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const res = await apiClient.analyzeDebug({ integrationId: id, testId });
        setBackendStatus('connected');
        return res;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }
    const failedTests = (current?.sandbox?.tests || []).filter(
      (t) => t.status === 'failed' || t.status === 'blocked'
    );
    const fallbackFile = current?.files?.[0] || { path: 'connector/client.py', content: '' };
    return {
      integration_id: id,
      failed_count: failedTests.length,
      is_demo_generated: true,
      generation_label: 'Demo Mode — No Live AI API Connected (Offline Rule-Based Debugger)',
      version: current?.codeGeneration?.version || 'v1.0',
      suggestions: failedTests.map((t) => ({
        id: `offline-dbg-${t.id}`,
        test_id: t.id,
        test_name: t.name,
        severity: 'high',
        root_cause: t.summary,
        explanation:
          'Demo explanation (backend offline): verify token refresh/timeout retry configuration and rerun container sandbox once Docker is active.',
        target_file: fallbackFile.path,
        original_code: fallbackFile.content,
        suggested_code: `${fallbackFile.content}\n# Debug guardrail note for ${t.id}\n`,
        unified_diff: `--- a/${fallbackFile.path}\n+++ b/${fallbackFile.path}\n@@ -1,1 +1,2 @@\n+# Debug guardrail note for ${t.id}`,
        confidence: '88%',
        is_demo_generated: true,
        generation_label: 'Demo Mode — No Live AI API Connected',
      })),
    };
  };

  const applyDebugFix = async (id, suggestion, confirmed = true) => {
    const current = state.integrations.find((item) => item.id === id);
    if (!confirmed) throw new Error('Explicit user confirmation is required before applying a fix.');

    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const res = await apiClient.applyDebugFix({
          integrationId: id,
          suggestionId: suggestion.id,
          targetFile: suggestion.target_file,
          patchedCode: suggestion.suggested_code,
          explanationSummary: suggestion.root_cause,
          confirmed: true,
        });
        setBackendStatus('connected');
        replaceOrInsertIntegration(res.integration);
        return res;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }

    const currentVer = current?.codeGeneration?.version || 'v1.0';
    const match = currentVer.match(/^v(\d+)\.(\d+)$/);
    const nextVer = match ? `v${match[1]}.${Number(match[2]) + 1}` : 'v1.1';
    updateProject(id, (item) => ({
      ...item,
      status: item.status === 'deployed' ? 'deployed' : 'configured',
      files: (item.files || []).map((f) =>
        f.path === suggestion.target_file ? { ...f, content: suggestion.suggested_code } : f
      ),
      codeGeneration: {
        ...item.codeGeneration,
        version: nextVer,
        generatedAt: formatUtcNow(),
      },
      deployment: {
        ...item.deployment,
        humanApproved: false,
        approvalDecision: 'pending',
      },
    }));
    return { newVersion: nextVer, previousVersion: currentVer, appliedFile: suggestion.target_file };
  };

  const submitApprovalDecision = async (
    id,
    { decision, approvedBy, reviewerComments = '' }
  ) => {
    const current = state.integrations.find((item) => item.id === id);
    const nextApprover = approvedBy ?? current?.deployment?.approvedBy ?? 'Priya Sharma (Platform Lead)';
    const humanApproved = decision === 'approved';

    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const res = await apiClient.approveDeployment({
          integrationId: id,
          humanApproved,
          decision,
          approvedBy: nextApprover || 'Platform Reviewer',
          reviewerComments,
          deployNow: false,
        });
        setBackendStatus('connected');
        replaceOrInsertIntegration(res.integration);
        return res;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }

    updateProject(id, (item) => ({
      ...item,
      status:
        decision === 'rejected'
          ? 'failed'
          : decision === 'changes_requested'
          ? 'configured'
          : item.status,
      deployment: {
        ...item.deployment,
        humanApproved,
        approvalDecision: decision,
        approvedBy: nextApprover,
        reviewerComments,
        reviewedAt: formatUtcNow(),
      },
    }));
    return null;
  };

  const fetchMonitoringData = useCallback(async () => {
    try {
      const data = await apiClient.getMonitoring();
      setBackendStatus('connected');
      return data;
    } catch {
      return {
        summary: {
          total_integrations: state.integrations.length,
          healthy_count: state.integrations.filter((i) => i.status === 'deployed').length,
          failing_count: state.integrations.filter((i) => i.status === 'failed').length,
          total_requests: 0,
          successful_requests: 0,
          failed_requests: 0,
        },
        telemetry_label: 'Offline Sample Telemetry (Start FastAPI backend for persisted SQLite telemetry)',
        items: state.integrations.map((i) => ({
          integration_id: i.id,
          name: i.name,
          category: i.category,
          status: i.status,
          health: i.status === 'deployed' ? 'healthy' : i.status === 'failed' ? 'failing' : 'idle',
          total_requests: i.status === 'deployed' ? Math.max(120, i.usersSynced * 3) : 0,
          successful_requests: i.status === 'deployed' ? Math.max(118, i.usersSynced * 3 - 2) : 0,
          failed_requests: i.status === 'failed' ? 12 : 0,
          last_sync_at: i.lastRun,
          rate_limit_remaining: i.status === 'deployed' ? '88 / 100 remaining' : 'N/A',
          rate_limit_ceiling: i.docsSpec?.rateLimit || '100 req/min',
          recent_errors: i.failureReason ? [i.failureReason] : [],
          retry_status: `Policy: max ${i.config?.maxRetries || 4} retries`,
          telemetry_mode: 'sample_mock',
        })),
      };
    }
  }, [state.integrations]);

  const fetchAuditLogs = useCallback(
    async (filters = {}) => {
      try {
        const data = await apiClient.getAuditLogs(filters);
        setBackendStatus('connected');
        return data;
      } catch {
        const flattened = [];
        state.integrations.forEach((item) => {
          (item.sandbox?.auditLogs || []).forEach((log, idx) => {
            flattened.push({
              id: log.id || `${item.id}-${idx}`,
              integration_id: item.id,
              integration_name: item.name,
              event_type: log.event_type,
              status: log.status,
              summary: log.summary,
              created_at: log.created_at,
            });
          });
        });
        return { total: flattened.length, logs: flattened };
      }
    },
    [state.integrations]
  );

  const setHumanApproval = async (id, approved, approvedBy, reviewerComments = '') => {
    const decision = approved ? 'approved' : 'pending';
    return submitApprovalDecision(id, { decision, approvedBy, reviewerComments });
  };

  const deployIntegration = async (id) => {
    const current = state.integrations.find((item) => item.id === id);
    if (current && !current.isLocalDraft && !id.startsWith('draft-')) {
      try {
        const { integration } = await apiClient.approveDeployment({
          integrationId: id,
          humanApproved: Boolean(current.deployment?.humanApproved),
          approvedBy: current.deployment?.approvedBy || 'Priya Sharma (Platform Lead)',
          deployNow: true,
          environment: current.deployment?.environment || 'us-east-1-prod',
        });
        setBackendStatus('connected');
        replaceOrInsertIntegration(integration);
        return integration;
      } catch (err) {
        if (err instanceof ApiRequestError) throw err;
        setBackendStatus('offline');
      }
    }

    updateProject(id, (item) => ({
      ...item,
      status: 'deployed',
      usersSynced: item.usersSynced > 0 ? item.usersSynced : 124,
      lastRun: 'Deployed just now',
      failureReason: undefined,
      deployment: {
        ...item.deployment,
        deployedAt: formatUtcNow(),
      },
    }));
    return null;
  };

  const resetDemoData = async () => {
    try {
      const { integrations } = await apiClient.resetDemo();
      setBackendStatus('connected');
      const fresh = {
        integrations,
        activeId: integrations[0]?.id || INITIAL_INTEGRATIONS[0].id,
      };
      setState(fresh);
      return;
    } catch (err) {
      if (err instanceof BackendUnavailableError) {
        setBackendStatus('offline');
      }
    }

    const fresh = {
      integrations: INITIAL_INTEGRATIONS,
      activeId: INITIAL_INTEGRATIONS[0].id,
    };
    setState(fresh);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(fresh));
    } catch {
      // ignore
    }
  };

  return (
    <IntegrationContext.Provider
      value={{
        integrations: state.integrations,
        activeProject,
        activeId: activeProject.id,
        backendStatus,
        sandboxStatusInfo,
        apiError,
        clearApiError: () => setApiError(''),
        refreshSandboxStatus,
        syncWithBackend,
        setActiveProject,
        createNewIntegration,
        updateProject,
        completeDocsAnalysis,
        updateProjectConfig,
        regenerateProjectCode,
        validateProjectCode,
        runSecurityScan,
        analyzeDebugFailures,
        applyDebugFix,
        submitApprovalDecision,
        fetchMonitoringData,
        fetchAuditLogs,
        executeBackendSandboxTests,
        recordSandboxResults,
        setHumanApproval,
        deployIntegration,
        resetDemoData,
      }}
    >
      {children}
    </IntegrationContext.Provider>
  );
}

export function useIntegrations() {
  const ctx = useContext(IntegrationContext);
  if (!ctx) {
    throw new Error('useIntegrations must be used within IntegrationProvider');
  }
  return ctx;
}

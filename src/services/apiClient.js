const API_BASE = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');

export class BackendUnavailableError extends Error {
  constructor(message = 'Backend API is unreachable') {
    super(message);
    this.name = 'BackendUnavailableError';
  }
}

export class ApiRequestError extends Error {
  constructor(message, status, code = 'API_ERROR', details = null) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function fromApiIntegration(dto) {
  if (!dto) return null;
  return {
    id: dto.id,
    name: dto.name,
    category: dto.category,
    docsUrl: dto.docs_url,
    docsStatus: dto.docs_status,
    analyzedAt: dto.analyzed_at,
    status: dto.status,
    usersSynced: dto.users_synced ?? 0,
    lastRun: dto.last_run,
    failureReason: dto.failure_reason || undefined,
    docsSpec: dto.docs_spec
      ? {
          baseUrl: dto.docs_spec.base_url,
          authMethod: dto.docs_spec.auth_method,
          authMethods: dto.docs_spec.auth_methods || [],
          rateLimit: dto.docs_spec.rate_limit,
          paginationStyle: dto.docs_spec.pagination_style,
          specConfidence: dto.docs_spec.spec_confidence,
          extractionSource: dto.docs_spec.extraction_source || 'openapi_parser',
          specFormat: dto.docs_spec.spec_format || null,
          isDemoFallback: Boolean(dto.docs_spec.is_demo_fallback),
          fallbackReason: dto.docs_spec.fallback_reason || null,
          redirectsFollowed: dto.docs_spec.redirects_followed ?? 0,
          dnsRevalidations: dto.docs_spec.dns_revalidations ?? 0,
          summary: dto.docs_spec.summary || '',
          endpoints: dto.docs_spec.endpoints || [],
          analysisSteps: dto.docs_spec.analysis_steps || [],
        }
      : null,
    config: {
      language: dto.config?.language || 'python',
      aiModel: dto.config?.ai_model || 'claude-3-5-sonnet',
      maxRetries: dto.config?.max_retries ?? 4,
      pageSize: dto.config?.page_size ?? 50,
      syncInterval: dto.config?.sync_interval || 'Every 6 hours',
      features: {
        apiClient: dto.config?.features?.api_client ?? true,
        authSetup: dto.config?.features?.auth_setup ?? true,
        usersUsage: dto.config?.features?.users_usage ?? true,
        errorHandling: dto.config?.features?.error_handling ?? true,
        pagination: dto.config?.features?.pagination ?? true,
        logging: dto.config?.features?.logging ?? true,
      },
    },
    codeGeneration: {
      version: dto.code_generation?.version || 'v1.0',
      generatedAt: dto.code_generation?.generated_at || '',
      customInstruction: dto.code_generation?.custom_instruction || '',
      isDemoGenerated: dto.code_generation?.is_demo_generated ?? true,
      generationProvider: dto.code_generation?.generation_provider || 'deterministic_demo',
      generationLabel:
        dto.code_generation?.generation_label ||
        'Demo Mode — No Live AI API Connected (Deterministic Demo Generator)',
      validation: dto.code_generation?.validation || null,
      versionHistory: dto.code_generation?.version_history || [],
    },
    files: Array.isArray(dto.files)
      ? dto.files.map((f) => ({
          path: f.path,
          name: f.name,
          folder: f.folder,
          language: f.language,
          moduleKey: f.module_key,
          content: f.content,
        }))
      : [],
    sandbox: {
      lastRunAt: dto.sandbox?.last_run_at || null,
      environment: dto.sandbox?.environment || 'Isolated Docker Sandbox',
      sandboxStatus: dto.sandbox?.sandbox_status || 'ready',
      unavailableReason: dto.sandbox?.unavailable_reason || null,
      tests: (dto.sandbox?.tests || []).map((t) => ({
        id: t.id,
        name: t.name,
        category: t.category,
        status: t.status,
        durationMs: t.duration_ms ?? null,
        summary: t.summary,
        trace: t.trace,
      })),
      logs: dto.sandbox?.logs || [],
      auditLogs: dto.sandbox?.audit_logs || [],
    },
    deployment: {
      humanApproved: dto.deployment?.human_approved ?? false,
      approvalDecision:
        dto.deployment?.approval_decision || (dto.deployment?.human_approved ? 'approved' : 'pending'),
      approvedBy: dto.deployment?.approved_by || 'Priya Sharma (Platform Lead)',
      reviewerComments: dto.deployment?.reviewer_comments || '',
      reviewedAt: dto.deployment?.reviewed_at || null,
      deployedAt: dto.deployment?.deployed_at || null,
      environment: dto.deployment?.environment || 'us-east-1-prod',
      webhookEndpoint: dto.deployment?.webhook_endpoint || '',
    },
  };
}

export function toApiFeatures(features = {}) {
  return {
    api_client: Boolean(features.apiClient ?? true),
    auth_setup: Boolean(features.authSetup ?? true),
    users_usage: Boolean(features.usersUsage ?? true),
    error_handling: Boolean(features.errorHandling ?? true),
    pagination: Boolean(features.pagination ?? true),
    logging: Boolean(features.logging ?? true),
  };
}

async function requestJson(path, options = {}) {
  const url = `${API_BASE}${path}`;
  let response;
  try {
    response = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch {
    throw new BackendUnavailableError();
  }

  // Vite dev proxy returns 500/502/504 empty or HTML when FastAPI isn't started
  const contentType = response.headers.get('content-type') || '';
  if (response.status >= 502 && !contentType.includes('application/json')) {
    throw new BackendUnavailableError();
  }
  if (response.status === 500 && !contentType.includes('application/json')) {
    throw new BackendUnavailableError();
  }

  let data = null;
  if (contentType.includes('application/json')) {
    data = await response.json();
  }

  if (!response.ok) {
    const errObj = data?.error || {};
    throw new ApiRequestError(
      errObj.message || data?.detail || `Request failed with HTTP ${response.status}`,
      response.status,
      errObj.code || 'API_ERROR',
      errObj.details || null
    );
  }

  return data;
}

export const apiClient = {
  async health() {
    return requestJson('/api/health', { method: 'GET' });
  },

  async listIntegrations() {
    const data = await requestJson('/api/integrations', { method: 'GET' });
    return {
      summary: data.summary,
      integrations: (data.integrations || []).map(fromApiIntegration),
    };
  },

  async getIntegration(id) {
    const data = await requestJson(`/api/integrations/${encodeURIComponent(id)}`, {
      method: 'GET',
    });
    return fromApiIntegration(data);
  },

  async resetDemo() {
    const data = await requestJson('/api/integrations/reset', { method: 'POST' });
    return {
      summary: data.summary,
      integrations: (data.integrations || []).map(fromApiIntegration),
    };
  },

  async analyzeDocumentation({ integrationId, appName, docsUrl, category, sourceMode = 'auto' }) {
    const data = await requestJson('/api/documentation/analyze', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId || null,
        app_name: appName,
        docs_url: docsUrl,
        category: category || null,
        source_mode: sourceMode,
      }),
    });
    return {
      analysisStatus: data.analysis_status,
      isDemoFallback: Boolean(data.is_demo_fallback),
      fallbackReason: data.fallback_reason || null,
      integration: fromApiIntegration(data.integration),
    };
  },

  async configureIntegration({ integrationId, config, invalidateSandbox = true }) {
    const data = await requestJson('/api/integration/configure', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        language: config.language,
        ai_model: config.aiModel,
        max_retries: Number(config.maxRetries),
        page_size: Number(config.pageSize),
        sync_interval: config.syncInterval,
        features: toApiFeatures(config.features),
        invalidate_sandbox: invalidateSandbox,
      }),
    });
    return fromApiIntegration(data);
  },

  async generateCode({ integrationId, customInstruction = '', incrementVersion = true }) {
    const data = await requestJson('/api/code/generate', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        custom_instruction: customInstruction,
        increment_version: incrementVersion,
      }),
    });
    return {
      version: data.version,
      isDemoGenerated: data.is_demo_generated,
      generationProvider: data.generation_provider,
      generationLabel: data.generation_label,
      validation: data.validation,
      files: data.files,
      integration: fromApiIntegration(data.integration),
    };
  },

  async validateCode({ integrationId, language, files }) {
    return requestJson('/api/code/validate', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId || null,
        language: language || null,
        files: files || null,
      }),
    });
  },

  async getSandboxStatus() {
    return requestJson('/api/sandbox/status', { method: 'GET' });
  },

  async runSandboxTests({ integrationId, scenario = 'standard', testId = null }) {
    const data = await requestJson('/api/sandbox/test', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        scenario,
        test_id: testId,
      }),
    });
    return {
      sandboxAvailable: data.sandbox_available,
      sandboxStatus: data.sandbox_status,
      unavailableReason: data.unavailable_reason || null,
      passedCount: data.passed_count,
      totalCount: data.total_count,
      allPassed: data.all_passed,
      integration: fromApiIntegration(data.integration),
    };
  },

  async approveDeployment({
    integrationId,
    humanApproved = false,
    decision = null,
    approvedBy,
    reviewerComments = '',
    deployNow = true,
    environment = 'us-east-1-prod',
  }) {
    const data = await requestJson('/api/deployment/approve', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        human_approved: humanApproved,
        decision,
        approved_by: approvedBy,
        reviewer_comments: reviewerComments,
        deploy_now: deployNow,
        environment,
      }),
    });
    return {
      integrationId: data.integration_id,
      deployed: data.deployed,
      readinessStatus: data.readiness_status,
      readinessChecks: data.readiness_checks,
      integration: fromApiIntegration(data.integration),
    };
  },

  async runSecurityScan({ integrationId, language = null, files = null }) {
    const data = await requestJson('/api/security/scan', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId || null,
        language,
        files,
      }),
    });
    return {
      integrationId: data.integration_id,
      report: data.report,
      integration: data.integration ? fromApiIntegration(data.integration) : null,
    };
  },

  async analyzeDebug({ integrationId, testId = null }) {
    return requestJson('/api/debug/analyze', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        test_id: testId,
      }),
    });
  },

  async applyDebugFix({
    integrationId,
    suggestionId,
    targetFile,
    patchedCode,
    explanationSummary = '',
    confirmed = true,
  }) {
    const data = await requestJson('/api/debug/apply', {
      method: 'POST',
      body: JSON.stringify({
        integration_id: integrationId,
        suggestion_id: suggestionId,
        target_file: targetFile,
        patched_code: patchedCode,
        explanation_summary: explanationSummary,
        confirmed,
      }),
    });
    return {
      integrationId: data.integration_id,
      previousVersion: data.previous_version,
      newVersion: data.new_version,
      appliedFile: data.applied_file,
      validation: data.validation,
      integration: fromApiIntegration(data.integration),
    };
  },

  async getMonitoring() {
    return requestJson('/api/monitoring', { method: 'GET' });
  },

  async getAuditLogs({ integrationId = null, eventType = null } = {}) {
    const params = new URLSearchParams();
    if (integrationId) params.set('integration_id', integrationId);
    if (eventType) params.set('event_type', eventType);
    const qs = params.toString();
    return requestJson(`/api/audit-logs${qs ? `?${qs}` : ''}`, { method: 'GET' });
  },
};

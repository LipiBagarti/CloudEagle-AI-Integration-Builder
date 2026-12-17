import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import JSZip from 'jszip';

import { INITIAL_INTEGRATIONS } from '../src/data/demoIntegrations.js';
import { validateDocsUrl, extractDocsSpecification } from '../src/utils/docAnalyzer.js';
import { generateIntegrationFiles } from '../src/utils/codeGenerator.js';
import { fromApiIntegration, toApiFeatures } from '../src/services/apiClient.js';
import { createSandboxTests } from '../src/data/demoIntegrations.js';

const ROOT = path.resolve(process.cwd());

test('Router and sidebar navigation include all 10 workspace, pipeline, and ops pages', () => {
  const appSrc = fs.readFileSync(path.join(ROOT, 'src/App.jsx'), 'utf8');
  const shellSrc = fs.readFileSync(path.join(ROOT, 'src/components/AppShell.jsx'), 'utf8');

  for (const route of [
    '/',
    '/connect',
    '/configure',
    '/code',
    '/security',
    '/sandbox',
    '/debug',
    '/deploy',
    '/monitoring',
    '/audit-logs',
  ]) {
    assert.ok(appSrc.includes(`path="${route}"`), `App.jsx missing route ${route}`);
    assert.ok(shellSrc.includes(`to: '${route}'`), `AppShell.jsx missing nav link ${route}`);
  }

  assert.equal(createSandboxTests('pending', 'Calendly').length, 9);
});

test('Documentation URL validator rejects invalid URLs and accepts HTTPS URLs', () => {
  assert.equal(validateDocsUrl('').valid, false);
  assert.equal(validateDocsUrl('ftp://example.com').valid, false);
  assert.equal(validateDocsUrl('not-a-url').valid, false);
  assert.equal(
    validateDocsUrl('https://developer.calendly.com/api-docs/4b402d5ab3edd-calendly-developer').valid,
    true
  );

  const spec = extractDocsSpecification('Calendly', 'https://developer.calendly.com/api-docs');
  assert.equal(spec.baseUrl, 'https://api.calendly.com');
  assert.ok(spec.endpoints.length >= 3);
});

test('Code generator creates modular Python, TypeScript, and Go bundles and safe .env.example', async () => {
  const calendly = INITIAL_INTEGRATIONS[0];
  const pyFiles = generateIntegrationFiles(calendly);
  const paths = pyFiles.map((f) => f.path);

  for (const expected of [
    'calendly_connector/__init__.py',
    'calendly_connector/config.py',
    'calendly_connector/client.py',
    'calendly_connector/auth.py',
    'calendly_connector/users.py',
    'calendly_connector/usage.py',
    'calendly_connector/exceptions.py',
    'calendly_connector/pagination.py',
    'calendly_connector/logger.py',
    '.env.example',
    'requirements.txt',
    'README.md',
  ]) {
    assert.ok(paths.includes(expected), `Missing Python file: ${expected}`);
  }

  // Verify .env.example contains no populated secrets
  const envExample = pyFiles.find((f) => f.path === '.env.example').content;
  for (const line of envExample.split('\n')) {
    if (/SECRET=|TOKEN=|API_KEY=|CLIENT_ID=/.test(line)) {
      assert.equal(line.split('=')[1].trim(), '');
    }
  }

  // Verify ZIP packaging produces a valid readable archive containing every file
  const zip = new JSZip();
  pyFiles.forEach((f) => zip.file(f.path, f.content));
  const zipBuffer = await zip.generateAsync({ type: 'uint8array' });
  const loaded = await JSZip.loadAsync(zipBuffer);
  for (const expected of paths) {
    assert.ok(loaded.files[expected], `ZIP archive missing ${expected}`);
    const extracted = await loaded.files[expected].async('string');
    assert.ok(extracted.length > 0);
  }

  // Verify TypeScript and Go switching
  const tsFiles = generateIntegrationFiles({
    ...calendly,
    config: { ...calendly.config, language: 'typescript' },
  });
  assert.ok(tsFiles.some((f) => f.path === 'src/client.ts'));

  const goFiles = generateIntegrationFiles({
    ...calendly,
    config: { ...calendly.config, language: 'go' },
  });
  assert.ok(goFiles.some((f) => f.path === 'client.go'));
});

test('apiClient DTO mappers translate snake_case backend payloads cleanly', () => {
  const mapped = fromApiIntegration({
    id: 'int-test',
    name: 'TestApp',
    category: 'SaaS',
    docs_url: 'https://demo.integrateai.io/openapi.json',
    docs_status: 'completed',
    analyzed_at: '2026-12-17 10:00 UTC',
    status: 'sandbox_passed',
    users_synced: 42,
    last_run: 'Just now',
    docs_spec: {
      base_url: 'https://api.test.io',
      auth_method: 'OAuth2',
      auth_methods: [{ name: 'OAuth2', scheme_type: 'oauth2', location: 'header', scopes: ['users:read'] }],
      rate_limit: '100 req/min',
      pagination_style: 'Cursor',
      spec_confidence: '98%',
      extraction_source: 'demo_fixture_openapi_json',
      summary: 'Summary',
      endpoints: [{ method: 'GET', path: '/users', purpose: 'List users' }],
    },
    config: {
      language: 'python',
      ai_model: 'claude-3-5-sonnet',
      max_retries: 4,
      page_size: 50,
      sync_interval: 'Every 6 hours',
      features: {
        api_client: true,
        auth_setup: true,
        users_usage: true,
        error_handling: true,
        pagination: true,
        logging: true,
      },
    },
    code_generation: {
      version: 'v1.0',
      generated_at: '2026-12-17 10:00 UTC',
      custom_instruction: '',
      is_demo_generated: true,
      generation_provider: 'deterministic_demo',
      generation_label: 'Deterministic Demo Generator',
    },
    files: [],
    sandbox: {
      last_run_at: null,
      environment: 'Isolated Docker Sandbox',
      sandbox_status: 'ready',
      tests: [],
      logs: [],
      audit_logs: [],
    },
    deployment: {
      human_approved: false,
      approved_by: 'Engineer',
      deployed_at: null,
      environment: 'us-east-1-prod',
      webhook_endpoint: 'https://hooks.example.com/int-test',
    },
  });

  assert.equal(mapped.docsUrl, 'https://demo.integrateai.io/openapi.json');
  assert.equal(mapped.codeGeneration.isDemoGenerated, true);
  assert.equal(mapped.docsSpec.authMethods.length, 1);
  assert.deepEqual(toApiFeatures(mapped.config.features), {
    api_client: true,
    auth_setup: true,
    users_usage: true,
    error_handling: true,
    pagination: true,
    logging: true,
  });
});

test('Design system barrel exports reusable primitives used across all 6 screens', () => {
  const barrelSrc = fs.readFileSync(path.join(ROOT, 'src/components/ui/index.js'), 'utf8');
  for (const symbol of [
    'Button',
    'Card',
    'CardHeader',
    'TextInput',
    'SelectInput',
    'Modal',
    'SecurityAlert',
    'ProgressStepper',
    'EndpointCard',
    'EndpointDetailsPanel',
  ]) {
    assert.ok(barrelSrc.includes(symbol), `ui/index.js missing export ${symbol}`);
  }

  const connectSrc = fs.readFileSync(path.join(ROOT, 'src/pages/ConnectAppPage.jsx'), 'utf8');
  assert.ok(connectSrc.includes('endpoint-search-input'), 'ConnectAppPage missing searchable input');
  assert.ok(
    connectSrc.includes('Extracted API Endpoints Table'),
    'ConnectAppPage missing accessible endpoints table'
  );
  assert.ok(
    connectSrc.includes('Documentation Analysis Progress'),
    'ConnectAppPage missing documentation analysis progress panel'
  );

  for (const pageFile of [
    'src/pages/DashboardPage.jsx',
    'src/pages/ConnectAppPage.jsx',
    'src/pages/ConfigurePage.jsx',
    'src/pages/CodeGenerationPage.jsx',
    'src/pages/SecurityScanPage.jsx',
    'src/pages/SandboxTestingPage.jsx',
    'src/pages/DebugFixPage.jsx',
    'src/pages/DeploymentPage.jsx',
    'src/pages/MonitoringPage.jsx',
    'src/pages/AuditLogsPage.jsx',
  ]) {
    const pageSrc = fs.readFileSync(path.join(ROOT, pageFile), 'utf8');
    assert.ok(
      pageSrc.includes("../components/ui"),
      `${pageFile} does not import shared UI primitives`
    );
  }

  const codeGenSrc = fs.readFileSync(path.join(ROOT, 'src/pages/CodeGenerationPage.jsx'), 'utf8');
  assert.ok(
    codeGenSrc.includes('Demo Mode — No Live AI API Connected'),
    'CodeGenerationPage missing honest Demo Mode banner'
  );

  assert.ok(
    INITIAL_INTEGRATIONS.some((item) => item.id === 'int-calendly' && item.name === 'Calendly'),
    'INITIAL_INTEGRATIONS missing Calendly reference example'
  );
});

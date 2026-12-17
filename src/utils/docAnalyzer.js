import { SAAS_PRESETS } from '../data/demoIntegrations.js';

export function validateDocsUrl(url) {
  if (!url || !url.trim()) {
    return { valid: false, reason: 'Please enter an API documentation URL.' };
  }
  try {
    const parsed = new URL(url.trim());
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
      return { valid: false, reason: 'Documentation URL must start with https:// or http://.' };
    }
    return { valid: true, hostname: parsed.hostname };
  } catch {
    return { valid: false, reason: 'Enter a valid URL (e.g. https://developer.calendly.com/api-docs).' };
  }
}

export function extractDocsSpecification(appName, docsUrl) {
  const cleanName = (appName || '').trim();
  const cleanUrl = (docsUrl || '').trim();

  const matchedPreset = SAAS_PRESETS.find(
    (p) =>
      p.name.toLowerCase() === cleanName.toLowerCase() ||
      cleanUrl.toLowerCase().includes(p.name.toLowerCase().split(' ')[0])
  );

  if (matchedPreset) {
    return {
      baseUrl: matchedPreset.baseUrl,
      authMethod: matchedPreset.authMethod,
      rateLimit: matchedPreset.rateLimit,
      paginationStyle: matchedPreset.paginationStyle,
      specConfidence: '98%',
      extractionSource: 'demo_fixture_offline',
      specFormat: 'Offline Preset Demo Fixture',
      isDemoFallback: true,
      fallbackReason: 'Backend server offline — using clearly labelled local Demo Fixture.',
      endpoints: matchedPreset.endpoints,
    };
  }

  let slug = cleanName
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '')
    .slice(0, 24);
  if (!slug) slug = 'saasapp';

  let derivedHost = `api.${slug}.com`;
  try {
    const parsed = new URL(cleanUrl);
    const parts = parsed.hostname.replace(/^developers?\.|^docs\.|^api\./i, '');
    if (parts) derivedHost = `api.${parts}`;
  } catch {
    // keep fallback
  }

  return {
    baseUrl: `https://${derivedHost}/v1`,
    authMethod: 'OAuth 2.0 Bearer Token (RFC 6750)',
    rateLimit: '120 req/min (X-RateLimit-Remaining + Retry-After)',
    paginationStyle: 'Cursor (next_cursor / limit)',
    specConfidence: '94%',
    extractionSource: 'demo_fixture_offline',
    specFormat: 'Offline Fallback Template',
    isDemoFallback: true,
    fallbackReason: 'Backend server offline — using clearly labelled local Demo Template.',
    endpoints: [
      { method: 'GET', path: '/users', purpose: `List provisioned ${cleanName || 'workspace'} users` },
      { method: 'GET', path: '/usage/licenses', purpose: 'Active seat assignments & billing tier' },
      { method: 'GET', path: '/audit/activity', purpose: 'Last active login timestamps & events' },
      { method: 'POST', path: '/oauth/token', purpose: 'Refresh & rotate short-lived access token' },
    ],
  };
}

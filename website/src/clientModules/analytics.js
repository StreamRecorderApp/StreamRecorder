/**
 * Lightweight privacy-friendly analytics helpers for the docs site.
 *
 * Page views are handled by GoatCounter's own script (docusaurus.config.js).
 * This module adds:
 * - campaign events when a visitor arrives with UTM parameters (kept per session);
 * - download events for links to GitHub Releases, attributed to the UTM source.
 *
 * Event paths (GoatCounter "event" mode):
 *   campaign/visit/<source>
 *   download/latest/<source>
 *   download/<platform-or-asset>/<source>
 */

const RELEASES_PATH = '/StreamRecorderApp/StreamRecorder/releases';
const ATTRIBUTION_KEY = 'sr_analytics_attribution';
const VISIT_KEY_PREFIX = 'sr_analytics_visit_';

export function sanitizeSource(value) {
  if (!value) return '';
  return String(value)
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32);
}

export function classifyDownloadHref(href, baseUrl) {
  if (!href) return null;
  let url;
  try {
    url = new URL(href, baseUrl || 'https://streamrecorderapp.github.io');
  } catch (error) {
    return null;
  }
  if (url.hostname !== 'github.com') return null;
  const path = url.pathname.replace(/\/+$/, '');
  if (path === `${RELEASES_PATH}/latest`) return 'latest';
  if (path.startsWith(`${RELEASES_PATH}/download/`)) {
    const filename = (path.split('/').pop() || '').toLowerCase();
    if (filename.endsWith('.exe') || filename.endsWith('.msi')) return 'windows';
    if (
      filename.endsWith('.deb') ||
      filename.endsWith('.rpm') ||
      filename.endsWith('.appimage') ||
      filename.includes('.pkg.tar.zst')
    ) {
      return 'linux';
    }
    if (filename.includes('macos') || filename.endsWith('.dmg')) return 'macos';
    return 'asset';
  }
  return null;
}

export function readAttribution(search, storage) {
  const params = new URLSearchParams(search || '');
  let stored = null;
  try {
    const raw = storage && storage.getItem(ATTRIBUTION_KEY);
    if (raw) stored = JSON.parse(raw);
  } catch (error) {
    stored = null;
  }
  const fromParam = sanitizeSource(params.get('utm_source'));
  const source = fromParam || sanitizeSource(stored && stored.source);
  const medium = sanitizeSource(params.get('utm_medium')) || sanitizeSource(stored && stored.medium);
  const campaign =
    sanitizeSource(params.get('utm_campaign')) || sanitizeSource(stored && stored.campaign);
  const attribution = {
    source: source || 'direct',
    medium,
    campaign,
    hasCampaignParam: Boolean(fromParam),
  };
  if (fromParam && storage) {
    try {
      storage.setItem(
        ATTRIBUTION_KEY,
        JSON.stringify({ source, medium, campaign }),
      );
    } catch (error) {
      // Storage can be unavailable in private modes; attribution still works for this page.
    }
  }
  return attribution;
}

export function downloadEventPath(destination, source) {
  return `download/${destination}/${sanitizeSource(source) || 'direct'}`;
}

export function campaignEventPath(source) {
  return `campaign/visit/${sanitizeSource(source) || 'direct'}`;
}

function sendEvent(payload) {
  try {
    const counter = window.goatcounter;
    if (counter && typeof counter.count === 'function') {
      counter.count(payload);
      return true;
    }
  } catch (error) {
    // Analytics must never break navigation.
  }
  return false;
}

function trackCampaignVisit() {
  const attribution = readAttribution(window.location.search, window.sessionStorage);
  if (!attribution.hasCampaignParam) return;
  const visitKey = `${VISIT_KEY_PREFIX}${attribution.source}_${attribution.campaign}`;
  try {
    if (window.sessionStorage.getItem(visitKey)) return;
    window.sessionStorage.setItem(visitKey, '1');
  } catch (error) {
    // If storage is blocked, count the visit anyway.
  }
  const detail = [attribution.medium, attribution.campaign].filter(Boolean).join(' / ');
  sendEvent({
    path: campaignEventPath(attribution.source),
    title: `Campaign visit: ${attribution.source}${detail ? ` (${detail})` : ''}`,
    event: true,
  });
}

function trackDownloadClick(event) {
  const target =
    event.target && typeof event.target.closest === 'function'
      ? event.target.closest('a[href]')
      : null;
  if (!target) return;
  const destination = classifyDownloadHref(target.getAttribute('href'), window.location.href);
  if (!destination) return;
  const attribution = readAttribution(window.location.search, window.sessionStorage);
  const label = (target.getAttribute('aria-label') || target.textContent || '')
    .trim()
    .replace(/\s+/g, ' ')
    .slice(0, 80);
  const sourceDetail = attribution.source;
  sendEvent({
    path: downloadEventPath(destination, attribution.source),
    title: `Download ${destination} from ${sourceDetail}${label ? `: ${label}` : ''}`,
    event: true,
  });
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  document.addEventListener('click', trackDownloadClick, true);
  if (document.readyState === 'complete') {
    trackCampaignVisit();
  } else {
    window.addEventListener('load', trackCampaignVisit, { once: true });
  }
}

import React, { useState } from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import useBaseUrl from '@docusaurus/useBaseUrl';
import Layout from '@theme/Layout';
import LegalNotice from '@site/src/components/LegalNotice';
import { homeStructuredData } from '@site/src/data/seo';
import styles from './index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

const RESOURCES = [
  {
    title: 'How to install StreamRecorder',
    to: '/docs/guides/install-streamrecorder',
    body: 'Windows, macOS and Linux, from download to first launch and common warnings.',
  },
  {
    title: 'Record from the first segment',
    to: '/docs/guides/record-from-first-segment',
    body: 'Make the engine capture as soon as a model goes live instead of joining late.',
  },
  {
    title: 'HTTP 403 and 410 errors',
    to: '/docs/guides/http-403-410',
    body: 'Why CDN tokens expire, what the engine retries and what to check in the log.',
  },
  {
    title: 'Continuity gaps',
    to: '/docs/guides/continuity-gaps',
    body: 'What gap lines in the log mean and how stall recovery closes the recording.',
  },
  {
    title: 'Audio and video desync',
    to: '/docs/guides/audio-video-desync',
    body: 'How separate playlists stay aligned and what to check before reporting a problem.',
  },
  {
    title: 'StreamRecorderApp vs StreamRecorder.io',
    to: '/docs/compare/streamrecorder-vs-streamrecorder-io',
    body: 'Local, open source and GPL-3.0 versus a separate cloud recording service.',
  },
  {
    title: 'Responsible recording',
    to: '/docs/responsible-use',
    body: 'Public is not permission. Platform terms, creator rights, 18+ and local law.',
  },
  {
    title: 'Verify downloads',
    to: '/docs/verify',
    body: 'Check release assets with SHA-256 checksums and the OpenPGP signature.',
  },
  {
    title: 'Privacy and data flow',
    to: '/docs/privacy',
    body: 'What the app sends, what stays local and how the docs site analytics work.',
  },
  {
    title: 'Open source and self-hosted',
    to: '/docs/self-hosted',
    body: 'GPL-3.0 source, desktop app, Docker and the headless engine.',
  },
  {
    title: 'Platform support status',
    to: '/docs/platform-status',
    body: 'Support matrix and last review date for the four supported platforms.',
  },
];

const WORKSPACE_TABS = [
  { id: 'overview', label: 'Overview', icon: 'grid' },
  { id: 'live', label: 'Live', icon: 'record' },
  { id: 'viewer', label: 'Viewer', icon: 'eye' },
  { id: 'models', label: 'Models', icon: 'folder' },
  { id: 'library', label: 'Library', icon: 'library' },
];

const LIVE_MODELS = [
  { user: 'luna', platform: 'Chaturbate', tone: 'rec', state: 'Recording', detail: '01:12:08 · 1080p' },
  { user: 'mira', platform: 'Stripchat', tone: 'rec', state: 'Recording', detail: '00:18:44 · 720p' },
  { user: 'vera', platform: 'AmateurTV', tone: 'online', state: 'Online', detail: 'Waiting for a slot' },
  { user: 'noa', platform: 'CamSoda', tone: 'off', state: 'Offline', detail: 'Last seen 3 h ago' },
  { user: 'sol', platform: 'Stripchat', tone: 'paused', state: 'Paused', detail: 'Resume from the menu' },
];

const CAMERAS = [
  { name: 'luna', platform: 'Chaturbate', selected: true },
  { name: 'mira', platform: 'Stripchat' },
  { name: 'sol', platform: 'Stripchat' },
  { name: 'vera', platform: 'AmateurTV' },
  { name: 'iris', platform: 'CamSoda' },
  { name: 'noa', platform: 'Chaturbate' },
  { name: null },
  { name: null },
  { name: null },
];

const LIBRARY_ROWS = [
  { file: 'luna-Chaturbate-2026-12-26T23_14_08+01_00.mp4', meta: '02:14:34 · 3.4 GB', tag: 'Favorite' },
  { file: 'mira-Stripchat-2026-12-26T21_02_17+01_00.mp4', meta: '00:48:12 · 1.1 GB', tag: 'Unseen' },
  { file: 'nova-Chaturbate-2026-12-25T22_41_52+01_00.mp4', meta: '03:06:20 · 4.8 GB', tag: 'Clip saved' },
  { file: 'vera-AmateurTV-2026-12-25T20_15_03+01_00.mp4', meta: '01:22:09 · 2.2 GB', tag: 'Tagged' },
];

const PLATFORMS = [
  {
    name: 'Chaturbate',
    sample: 'chaturbate.com/user',
    slug: 'chaturbate',
    body: 'Records public rooms with video and audio. One-use stream links are requested again for the viewer without interrupting the capture.',
  },
  {
    name: 'Stripchat',
    sample: 'stripchat.com/user',
    slug: 'stripchat',
    body: 'Handles localized room URLs such as es.stripchat.com/user and /es/user, with quality selection and automatic reconnection.',
  },
  {
    name: 'AmateurTV',
    sample: 'amateur.tv/es/user',
    slug: 'amateurtv',
    body: 'Decrypts public HLS SAMPLE-AES rooms and keeps EasyStream rooms connected as one session, even across resolution changes.',
  },
  {
    name: 'CamSoda',
    sample: 'camsoda.com/user',
    slug: 'camsoda',
    body: 'Uses CamSoda’s stream API and reports blocked rooms as not recordable, with a reason in the log instead of a broken file.',
  },
];

const ICON_PATHS = {
  search: (
    <>
      <circle cx="11" cy="11" r="6.8" />
      <path d="m16.2 16.2 4 4" />
    </>
  ),
  grid: (
    <>
      <rect x="3.8" y="3.8" width="6.4" height="6.4" rx="1.4" />
      <rect x="13.8" y="3.8" width="6.4" height="6.4" rx="1.4" />
      <rect x="3.8" y="13.8" width="6.4" height="6.4" rx="1.4" />
      <rect x="13.8" y="13.8" width="6.4" height="6.4" rx="1.4" />
    </>
  ),
  record: (
    <>
      <circle cx="12" cy="12" r="8.2" />
      <circle cx="12" cy="12" r="3.4" fill="currentColor" stroke="none" />
    </>
  ),
  eye: (
    <>
      <path d="M2.2 12s3.6-6.4 9.8-6.4S21.8 12 21.8 12s-3.6 6.4-9.8 6.4S2.2 12 2.2 12Z" />
      <circle cx="12" cy="12" r="2.7" />
    </>
  ),
  folder: (
    <path d="M3.5 6.8a1.8 1.8 0 0 1 1.8-1.8h4l2 2h7.4a1.8 1.8 0 0 1 1.8 1.8v7.4a1.8 1.8 0 0 1-1.8 1.8H5.3a1.8 1.8 0 0 1-1.8-1.8Z" />
  ),
  library: (
    <>
      <path d="M4.5 5.5h6v14h-6zM13.5 5.5h6v14h-6z" />
      <path d="M4.5 9.2h6M13.5 9.2h6" />
    </>
  ),
  chip: (
    <>
      <rect x="6.5" y="6.5" width="11" height="11" rx="2.2" />
      <path d="M9.8 3.5v3M14.2 3.5v3M9.8 17.5v3M14.2 17.5v3M3.5 9.8h3M3.5 14.2h3M17.5 9.8h3M17.5 14.2h3" />
    </>
  ),
  link: (
    <>
      <path d="M10.2 13.8a4.2 4.2 0 0 0 5.9 0l2.3-2.3a4.2 4.2 0 0 0-5.9-5.9l-1.1 1.1" />
      <path d="M13.8 10.2a4.2 4.2 0 0 0-5.9 0l-2.3 2.3a4.2 4.2 0 0 0 5.9 5.9l1.1-1.1" />
    </>
  ),
  check: <path d="m5 12.5 4.4 4.3L19 7" />,
  speaker: (
    <>
      <path d="M4 9.5h3L11.5 5.7v12.6L7 14.5H4z" />
      <path d="M15.5 8.6a4.8 4.8 0 0 1 0 6.8" />
    </>
  ),
};

function Icon({ name, size = 18 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {ICON_PATHS[name]}
    </svg>
  );
}

function CameraGrid({ compact = false }) {
  return (
    <div
      className={clsx(styles.camGrid, compact && styles.camGridCompact)}
      aria-hidden="true"
    >
      {CAMERAS.map((camera, index) =>
        camera.name ? (
          <div
            key={camera.name}
            className={clsx(styles.camTile, camera.selected && styles.camTileSelected)}
          >
            <div className={styles.camTop}>
              <span className={styles.camLive} />
              <span>{camera.platform}</span>
            </div>
            <div className={styles.camInitials}>{camera.name.slice(0, 2).toUpperCase()}</div>
            <div className={styles.camBottom}>
              <span>{camera.name}</span>
              {camera.selected && <Icon name="speaker" size={12} />}
            </div>
          </div>
        ) : (
          <div key={`empty-${index}`} className={styles.camEmpty}>
            Open slot
          </div>
        ),
      )}
    </div>
  );
}

function OverviewPanel() {
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Overview</h2>
        <span>At a glance</span>
      </div>
      <div className={styles.statGrid}>
        <div className={styles.stat}>
          <span>Recording now</span>
          <strong>
            2 <em>/ 4</em>
          </strong>
          <small>Watching on</small>
        </div>
        <div className={styles.stat}>
          <span>Rendering</span>
          <strong>42%</strong>
          <div className={styles.progress}>
            <i style={{ width: '42%' }} />
          </div>
          <small>nova · 00:38</small>
        </div>
        <div className={styles.stat}>
          <span>Models</span>
          <strong>4</strong>
          <small>2 online · 1 paused</small>
        </div>
        <div className={styles.stat}>
          <span>Free space</span>
          <strong>182 GB</strong>
          <small>1 disk</small>
        </div>
      </div>
      <div className={styles.deckCols}>
        <section className={styles.deckSection}>
          <h3>Live now</h3>
          <ul className={styles.miniList}>
            <li>
              <span className={clsx(styles.stateDot, styles.stateRec)} />
              <div>
                <b>luna</b>
                <small>Chaturbate · recording 01:12:08</small>
              </div>
            </li>
            <li>
              <span className={clsx(styles.stateDot, styles.stateRec)} />
              <div>
                <b>mira</b>
                <small>Stripchat · recording 00:18:44</small>
              </div>
            </li>
            <li>
              <span className={clsx(styles.stateDot, styles.stateOnline)} />
              <div>
                <b>vera</b>
                <small>AmateurTV · online, waiting</small>
              </div>
            </li>
          </ul>
        </section>
        <section className={styles.deckSection}>
          <h3>Render queue</h3>
          <div className={styles.queueRow}>
            <div>
              <b>nova</b>
              <small>Chaturbate · 1080p</small>
            </div>
            <span>42%</span>
          </div>
          <div className={styles.queueRow}>
            <div>
              <b>sol</b>
              <small>Stripchat · 720p</small>
            </div>
            <span>Queued</span>
          </div>
          <p className={styles.deckNote}>
            <b>Recent:</b> noa · 00:56:10
          </p>
        </section>
      </div>
    </>
  );
}

function LivePanel() {
  const toneClass = {
    rec: styles.stateRec,
    online: styles.stateOnline,
    off: styles.stateOff,
    paused: styles.statePaused,
  };
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Live</h2>
        <span>4 models · 2 recording</span>
      </div>
      <div className={styles.deckFilters} aria-hidden="true">
        <span className={styles.deckFilterOn}>All</span>
        <span>Recording</span>
        <span>Online</span>
        <span>Offline</span>
      </div>
      <ul className={styles.deckRows}>
        {LIVE_MODELS.map((model) => (
          <li key={model.user}>
            <span className={styles.modelAvatar}>{model.user.slice(0, 2).toUpperCase()}</span>
            <div className={styles.rowMain}>
              <b>{model.user}</b>
              <small>
                {model.platform} · {model.detail}
              </small>
            </div>
            <span className={styles.rowState}>
              <i className={clsx(styles.stateDot, toneClass[model.tone])} />
              {model.state}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}

function ViewerPanel() {
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Viewer</h2>
        <span>6 of 9 cameras</span>
      </div>
      <CameraGrid compact />
      <p className={styles.deckNote}>
        Audio on luna · Quality Auto · Recording continues in the background.
      </p>
    </>
  );
}

function ModelsPanel() {
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Models</h2>
        <span>4 models · 2 online</span>
      </div>
      <div className={styles.deckSearchRow} aria-hidden="true">
        <Icon name="search" size={13} />
        <span>Search model or paste a link</span>
      </div>
      <ul className={styles.deckRows}>
        {LIVE_MODELS.slice(0, 4).map((model) => (
          <li key={`${model.platform}-${model.user}`}>
            <span className={styles.modelAvatar}>{model.user.slice(0, 2).toUpperCase()}</span>
            <div className={styles.rowMain}>
              <b>{model.user}</b>
              <small>{model.platform}</small>
            </div>
            <span className={styles.platformTag}>{model.platform}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function LibraryPanel() {
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Library</h2>
        <span>128 videos · 92 GB</span>
      </div>
      <div className={styles.deckFilters} aria-hidden="true">
        <span className={styles.deckFilterOn}>Everything</span>
        <span>Continue</span>
        <span>Unseen</span>
        <span>Favorites</span>
      </div>
      <ul className={styles.deckRows}>
        {LIBRARY_ROWS.map((row) => (
          <li key={row.file} className={styles.libraryRow}>
            <span className={styles.playMark}>
              <Icon name="record" size={14} />
            </span>
            <div className={styles.rowMain}>
              <b>{row.file}</b>
              <small>
                {row.meta} · {row.tag}
              </small>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function WorkspaceDeck() {
  const [view, setView] = useState('overview');
  const logo = useBaseUrl('/img/icon.png');

  function onTabKey(event, index) {
    let next = index;
    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
      next = (index + 1) % WORKSPACE_TABS.length;
    } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
      next = (index - 1 + WORKSPACE_TABS.length) % WORKSPACE_TABS.length;
    } else if (event.key === 'Home') {
      next = 0;
    } else if (event.key === 'End') {
      next = WORKSPACE_TABS.length - 1;
    } else {
      return;
    }
    event.preventDefault();
    const target = WORKSPACE_TABS[next].id;
    setView(target);
    document.getElementById(`deck-tab-${target}`)?.focus();
  }

  const panels = {
    overview: <OverviewPanel />,
    live: <LivePanel />,
    viewer: <ViewerPanel />,
    models: <ModelsPanel />,
    library: <LibraryPanel />,
  };

  return (
    <div className={styles.deckWrap}>
      <div className={styles.deck}>
        <div className={styles.deckBar}>
          <div className={styles.deckBrand}>
            <img src={logo} width="20" height="20" alt="" />
            <span>StreamRecorder</span>
          </div>
          <div className={styles.deckStatus}>
            <span className={styles.livePulse} />
            Watching <span className={styles.deckCount}>4</span>
          </div>
          <div className={styles.deckSearch} aria-hidden="true">
            <Icon name="search" size={12} />
            <span>Search</span>
            <kbd>Ctrl K</kbd>
          </div>
        </div>
        <div className={styles.deckBody}>
          <div
            className={styles.deckSide}
            role="tablist"
            aria-label="Workspace preview"
            aria-orientation="vertical"
          >
            {WORKSPACE_TABS.map((tab, index) => (
              <button
                type="button"
                key={tab.id}
                id={`deck-tab-${tab.id}`}
                role="tab"
                aria-selected={view === tab.id}
                aria-controls={view === tab.id ? `deck-panel-${tab.id}` : undefined}
                tabIndex={view === tab.id ? 0 : -1}
                className={clsx(styles.deckTab, view === tab.id && styles.deckTabOn)}
                onClick={() => setView(tab.id)}
                onKeyDown={(event) => onTabKey(event, index)}
              >
                <Icon name={tab.icon} size={14} />
                <span>{tab.label}</span>
              </button>
            ))}
          </div>
          <div
            className={styles.deckMain}
            id={`deck-panel-${view}`}
            role="tabpanel"
            aria-labelledby={`deck-tab-${view}`}
          >
            {panels[view]}
          </div>
        </div>
      </div>
      <p className={styles.deckCaption}>
        Interactive preview with illustrative data. The real app connects to its own local engine.
      </p>
    </div>
  );
}

const DEMO_MODELS = [
  { user: 'model-0127', platform: 'Chaturbate', state: 'Recording' },
  { user: 'model-0127', platform: 'Stripchat', state: 'Online' },
  { user: 'model-0127', platform: 'AmateurTV', state: 'Offline' },
  { user: 'model-0127', platform: 'CamSoda', state: 'Paused' },
  { user: 'luna', platform: 'Chaturbate', state: 'Recording' },
  { user: 'mira', platform: 'Stripchat', state: 'Online' },
];

const LINK_SAMPLES = [
  { platform: 'Chaturbate', url: 'https://chaturbate.com/model-0127/' },
  { platform: 'Stripchat', url: 'https://stripchat.com/es/model-0127' },
  { platform: 'AmateurTV', url: 'https://www.amateur.tv/model-0127' },
  { platform: 'CamSoda', url: 'https://www.camsoda.com/model-0127' },
];

function parseDemoLink(input) {
  const raw = String(input || '').trim();
  if (!raw) return null;
  if (
    !/^(?:https?:\/\/)?(?:www\.)?(?:[a-z0-9-]+\.)*(?:chaturbate\.com|stripchat\.com|amateur\.tv|amateurtv\.com|camsoda\.com)(?:[/?#]|$)/i.test(
      raw,
    )
  ) {
    return null;
  }
  let url;
  try {
    url = new URL(/^https?:\/\//i.test(raw) ? raw : `https://${raw}`);
  } catch {
    return null;
  }
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  let platform = null;
  if (host === 'chaturbate.com' || host.endsWith('.chaturbate.com')) platform = 'Chaturbate';
  else if (host === 'stripchat.com' || host.endsWith('.stripchat.com')) platform = 'Stripchat';
  else if (host === 'amateur.tv' || host.endsWith('.amateur.tv') || host === 'amateurtv.com') platform = 'AmateurTV';
  else if (host === 'camsoda.com' || host.endsWith('.camsoda.com')) platform = 'CamSoda';
  if (!platform) return null;
  let parts;
  try {
    parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  } catch {
    return null;
  }
  if (
    (platform === 'Stripchat' || platform === 'AmateurTV') &&
    parts.length > 1 &&
    /^[a-z]{2}$/i.test(parts[0])
  ) {
    parts = parts.slice(1);
  }
  const user = parts[0] || '';
  if (!/^[A-Za-z0-9_.-]{1,64}$/.test(user)) return null;
  return { platform, user };
}

function LinkSearchDemo() {
  const [query, setQuery] = useState(LINK_SAMPLES[1].url);
  const parsed = parseDemoLink(query);
  const text = query.trim();
  const matches = parsed
    ? DEMO_MODELS.filter(
        (model) =>
          model.platform.toLowerCase() === parsed.platform.toLowerCase() &&
          model.user.toLowerCase() === parsed.user.toLowerCase(),
      )
    : DEMO_MODELS.filter((model) => !text || model.user.toLowerCase().includes(text.toLowerCase()));

  let status;
  if (parsed) {
    status = `${matches.length} exact match${matches.length === 1 ? '' : 'es'} on ${parsed.platform} for ${parsed.user}`;
  } else if (text) {
    status = `${matches.length} sample model${matches.length === 1 ? '' : 's'} matching “${text}”`;
  } else {
    status = `All ${DEMO_MODELS.length} sample models`;
  }

  return (
    <div className={styles.demoPanel}>
      <label className={styles.demoLabel} htmlFor="home-link-search">
        Paste a room link
      </label>
      <div className={styles.demoInputWrap}>
        <Icon name="search" size={17} />
        <input
          id="home-link-search"
          name="room-link"
          type="text"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="https://chaturbate.com/example_model/"
        />
      </div>
      <div className={styles.demoSamples}>
        <span>Try an example</span>
        <div className={styles.demoSampleButtons}>
          {LINK_SAMPLES.map((sample) => (
            <button
              type="button"
              key={sample.platform}
              className={clsx(styles.demoSampleBtn, query === sample.url && styles.demoSampleBtnOn)}
              aria-pressed={query === sample.url}
              onClick={() => setQuery(sample.url)}
            >
              {sample.platform}
            </button>
          ))}
        </div>
      </div>
      <p className={styles.demoStatus} role="status" aria-live="polite">
        {status}
      </p>
      <ul className={styles.demoResults}>
        {matches.map((model) => (
          <li key={`${model.platform}-${model.user}`}>
            <span className={styles.demoUser}>{model.user}</span>
            <span className={styles.demoPlatform}>{model.platform}</span>
            <span className={styles.demoState}>{model.state}</span>
          </li>
        ))}
        {matches.length === 0 && (
          <li className={styles.demoEmpty}>No sample model matches this search.</li>
        )}
      </ul>
    </div>
  );
}

function Hero() {
  return (
    <header className={styles.hero}>
      <div className={styles.container}>
        <div className={styles.heroInner}>
          <div className={styles.heroCopy}>
            <p className={styles.eyebrow}>Every live stream, kept.</p>
            <h1>Open-source live stream recorder</h1>
            <p className={styles.lead}>
              A local desktop recorder for Chaturbate, Stripchat, AmateurTV and CamSoda.
              It watches when you are away, records from the first segment, and files the
              result in a library you own.
            </p>
            <div className={styles.actions}>
              <Link
                className={clsx('button button--primary button--lg', styles.primary)}
                to="/docs/install"
              >
                Install StreamRecorder
              </Link>
              <Link
                className={clsx('button button--secondary button--lg', styles.secondary)}
                to="/docs/"
              >
                Read the docs
              </Link>
            </div>
            <p className={styles.heroNote}>
              Free and open source under GPL-3.0. Windows, macOS and Linux.
              No account, no cloud and no telemetry in the app. StreamRecorderApp is an
              independent project, not affiliated with StreamRecorder.io.
            </p>
          </div>
          <WorkspaceDeck />
        </div>
      </div>
    </header>
  );
}

function Pipeline() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>One check, then a file.</h2>
          <p>
            StreamRecorder separates watching from rendering. A dropped connection costs
            seconds, not the whole show.
          </p>
        </div>
        <ol className={styles.pipeline}>
          <li>
            <h3>Watch</h3>
            <p>
              The engine checks enabled models on your schedule and wakes when a stream
              goes live and public.
            </p>
          </li>
          <li>
            <h3>Capture</h3>
            <p>
              For standard HLS rooms, worker threads download playlists and segments with a
              browser-like HTTP session, validate each segment and write it to disk; ffmpeg
              handles AmateurTV HLS capture. If the stream stalls, the engine reconnects and
              keeps the recording.
            </p>
          </li>
          <li>
            <h3>Finish</h3>
            <p>
              When the show ends, segments are merged without re-encoding or re-encoded
              with your GPU or CPU. Stopping watching leaves queued renders running.
            </p>
          </li>
          <li>
            <h3>File</h3>
            <p>
              The MP4 is named from a template you choose and appears in the Library with
              thumbnails, tags, clips, stats and automatic cleanup.
            </p>
          </li>
        </ol>
      </div>
    </section>
  );
}

function ViewerSection() {
  return (
    <section className={clsx(styles.section, styles.bandDark)}>
      <div className={styles.container}>
        <div className={styles.featureSplit}>
          <div>
            <h2>Nine cameras. One quiet grid.</h2>
            <p>
              The Viewer section sits beside the recording list, so you can watch live
              streams while captures keep running in the background.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Up to nine streams in a grid, with saved camera sets.</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Drag tiles to reorder; keys 1–9 route audio to the tile you choose.</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>
                  Separate video and audio playlists stay in sync, with a quality selector
                  per tile.
                </span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Retry a dropped link without touching the ongoing recording.</span>
              </li>
            </ul>
            <Link className={styles.textLink} to="/docs/live-viewer">
              Read the viewer guide
            </Link>
          </div>
          <figure className={styles.viewerFigure}>
            <div className={styles.figureBar}>
              <span>Viewer</span>
              <span>6 of 9 cameras</span>
            </div>
            <CameraGrid />
            <figcaption>
              Layout diagram. Live streams replace the initials; the recording writes the
              real file.
            </figcaption>
          </figure>
        </div>
      </div>
    </section>
  );
}

function SearchSection() {
  return (
    <section className={clsx(styles.section, styles.bandSurface)}>
      <div className={styles.container}>
        <div className={styles.featureSplit}>
          <div>
            <h2>Paste the room link. Find the model.</h2>
            <p>
              When the same username exists on several platforms, a pasted room URL filters
              the exact model from that platform. It works in Live, Models, Viewer, Stats,
              Library and the Ctrl+K palette.
            </p>
            <p className={styles.smallNote}>
              Accepts links with or without https://, trailing slashes, language subdomains
              such as es.stripchat.com/user and language paths such as /es/user.
            </p>
            <Link className={styles.textLink} to="/docs/workspace#search-and-the-command-palette">
              See all search fields
            </Link>
          </div>
          <LinkSearchDemo />
        </div>
      </div>
    </section>
  );
}

function LibrarySection() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>A library that stays yours.</h2>
          <p>
            StreamRecorder reads your recordings folder instead of hiding files in a
            database. Metadata lives in small JSON files in your data folder, so moving the
            videos keeps your organization.
          </p>
        </div>
        <div className={styles.libraryLayout}>
          <div className={styles.libraryViews}>
            <h3>Views</h3>
            <ul>
              <li>Everything</li>
              <li>Continue watching</li>
              <li>Unseen</li>
              <li>Favorites</li>
              <li>Junk videos</li>
              <li>Playlists</li>
              <li>Models</li>
            </ul>
          </div>
          <div className={styles.libraryFeatures}>
            <div>
              <h3>Trim and save</h3>
              <p>
                Mark start and end with the keyboard and save a clip without
                re-encoding. The original stays untouched.
              </p>
            </div>
            <div>
              <h3>Compress old videos</h3>
              <p>
                Re-encode selected files with GPU or CPU and replace them only when the new
                file is smaller and keeps the same duration.
              </p>
            </div>
            <div>
              <h3>Stats without guesswork</h3>
              <p>
                Time recorded per hour and weekday, top models, last recording and storage
                totals, computed from your library.
              </p>
            </div>
            <div>
              <h3>Cleanup with guardrails</h3>
              <p>
                Delete by age or per-model size limit. Cleanup knows the recordings it
                owns, and favorites are never deleted.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function RenderingSection() {
  return (
    <section className={clsx(styles.section, styles.bandDark)}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Keep the stream, or make it smaller.</h2>
          <p>
            Finish every session the way you want. Copy mode is the default because it is
            instant and lossless; re-encoding is there when disk space matters more.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Merge without re-encoding</h3>
            <p>
              Joins segments without decoding. It is fast, keeps the original codec and
              quality, and works on any machine with no GPU.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Lossless and nearly instant</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Fixes timestamp resets and coherent gaps</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Default for most recordings</span>
              </li>
            </ul>
          </article>
          <article>
            <h3>Re-encode with GPU or CPU</h3>
            <p>
              Encodes a new H.264, HEVC or AV1 video with NVIDIA NVENC, AMD AMF, Intel
              Quick Sync, Linux VA-API or macOS VideoToolbox, falling back to CPU encoders
              when no hardware encoder is usable.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Smaller files in HEVC or AV1</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Optional watermark and per-model settings</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>GPU decoding when available</span>
              </li>
            </ul>
          </article>
        </div>
        <div className={styles.filenameStrip}>
          <span>Final video name</span>
          <code>{'{model_username}-{platform}-{DateTime}.mp4'}</code>
          <span className={styles.filenameNote}>
            Custom templates, merge gap, watermark and per-model overrides are in the{' '}
            <Link to="/docs/rendering">rendering guide</Link>.
          </span>
        </div>
      </div>
    </section>
  );
}

function PlatformsSection() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Four platforms, recorded properly.</h2>
          <p>
            Each adapter handles its own stream format, language-prefixed URLs and failure
            modes. Public rooms only.
          </p>
        </div>
        <ul className={styles.platformRows}>
          {PLATFORMS.map((platform) => (
            <li key={platform.slug}>
              <h3>{platform.name}</h3>
              <div>
                <p>{platform.body}</p>
                <code>{platform.sample}</code>
              </div>
              <Link to={`/docs/record-${platform.slug}`}>Platform guide</Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function ResourcesSection() {
  return (
    <section className={clsx(styles.section, styles.bandSurface)}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Guides, comparisons and trust pages.</h2>
          <p>
            Practical help for common recording issues, honest comparisons with other tools,
            and the facts behind privacy, downloads and responsible use.
          </p>
        </div>
        <ul className={styles.resourceGrid}>
          {RESOURCES.map((item) => (
            <li key={item.to}>
              <Link to={item.to}>{item.title}</Link>
              <p>{item.body}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function LocalBand() {
  return (
    <section className={styles.localBand}>
      <div className={styles.container}>
        <div className={styles.localInner}>
          <div>
            <h2>It runs on your machine.</h2>
            <p>
              Models, settings, logs and videos stay in folders you choose. The app has no
              account, no cloud service and no telemetry; this docs site uses cookieless
              GoatCounter analytics.
            </p>
            <Link className={styles.darkLink} to="/docs/privacy">
              Read the privacy and data-flow notes
            </Link>
          </div>
          <ul className={styles.localList}>
            <li>
              <strong>Local engine</strong>
              <span>
                A Python engine on 127.0.0.1; the desktop app is a Tauri client on Windows,
                macOS and Linux.
              </span>
            </li>
            <li>
              <strong>Open source</strong>
              <span>
                GPL-3.0 source, prebuilt installers and a headless Docker setup for a
                server.
              </span>
            </li>
            <li>
              <strong>English and Spanish</strong>
              <span>
                The interface, engine logs, notifications, tray menu and update notes follow
                the language you choose.
              </span>
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}

function Closing() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.closeInner}>
          <div>
            <h2>Install it. Add a room. Leave it watching.</h2>
            <p>
              Prebuilt installers for Windows, macOS and Linux, plus the full documentation
              for syncing models across machines and running the engine headless.
            </p>
          </div>
          <div className={styles.closeActions}>
            <Link
              className={clsx('button button--primary button--lg', styles.primary)}
              to="/docs/install"
            >
              Install StreamRecorder
            </Link>
            <Link
              className={clsx('button button--secondary button--lg', styles.secondary)}
              href={`${REPO}/releases/latest`}
            >
              Latest release
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

export default function Home() {
  return (
    <Layout
      title="StreamRecorderApp - Open-source live stream recorder"
      description="StreamRecorderApp is a free, open-source desktop app that records public Chaturbate, Stripchat, AmateurTV and CamSoda live streams into a local MP4 library."
    >
      <Head>
        <script type="application/ld+json">{JSON.stringify(homeStructuredData('en'))}</script>
      </Head>
      <Hero />
      <main>
        <Pipeline />
        <ViewerSection />
        <SearchSection />
        <LibrarySection />
        <RenderingSection />
        <PlatformsSection />
        <ResourcesSection />
        <LocalBand />
        <Closing />
        <section className={styles.legalSection}>
          <div className={styles.container}>
            <LegalNotice locale="en" />
          </div>
        </section>
      </main>
    </Layout>
  );
}

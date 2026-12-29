import React, { useState } from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import useBaseUrl from '@docusaurus/useBaseUrl';
import Layout from '@theme/Layout';
import LegalNotice from '@site/src/components/LegalNotice';
import { homeStructuredData } from '@site/src/data/seo';
import styles from '@site/src/pages/index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

const RESOURCES = [
  {
    title: 'Cómo instalar StreamRecorder',
    to: '/docs/guides/install-streamrecorder',
    body: 'Windows, macOS y Linux, desde la descarga hasta el primer arranque y los avisos habituales.',
  },
  {
    title: 'Grabar desde el primer segmento',
    to: '/docs/guides/record-from-first-segment',
    body: 'Haz que el motor capture en cuanto el modelo entra en directo en vez de llegar tarde.',
  },
  {
    title: 'Errores HTTP 403 y 410',
    to: '/docs/guides/http-403-410',
    body: 'Por qué caducan los tokens de la CDN, qué reintenta el motor y qué revisar en el registro.',
  },
  {
    title: 'Huecos de continuidad',
    to: '/docs/guides/continuity-gaps',
    body: 'Qué significan las líneas de hueco y cómo la recuperación cierra la grabación.',
  },
  {
    title: 'Audio y vídeo desincronizados',
    to: '/docs/guides/audio-video-desync',
    body: 'Cómo se alinean las listas separadas y qué comprobar antes de informar de un fallo.',
  },
  {
    title: 'StreamRecorderApp frente a StreamRecorder.io',
    to: '/docs/compare/streamrecorder-vs-streamrecorder-io',
    body: 'Local, open source y GPL-3.0 frente a un servicio de grabación en la nube distinto.',
  },
  {
    title: 'Grabación responsable',
    to: '/docs/responsible-use',
    body: 'Que sea público no es permiso. Términos de plataformas, derechos, 18+ y ley local.',
  },
  {
    title: 'Verificar descargas',
    to: '/docs/verify',
    body: 'Comprueba los archivos con sumas SHA-256 y la firma OpenPGP publicada.',
  },
  {
    title: 'Privacidad y flujo de datos',
    to: '/docs/privacy',
    body: 'Qué envía la app, qué se queda en local y cómo funciona la analítica de la web.',
  },
  {
    title: 'Open source y autoalojado',
    to: '/docs/self-hosted',
    body: 'Código GPL-3.0, app de escritorio, Docker y el motor sin interfaz.',
  },
  {
    title: 'Estado de soporte de plataformas',
    to: '/docs/platform-status',
    body: 'Matriz de soporte y última fecha de revisión de las cuatro plataformas.',
  },
];

const WORKSPACE_TABS = [
  { id: 'overview', label: 'Resumen', icon: 'grid' },
  { id: 'live', label: 'En directo', icon: 'record' },
  { id: 'viewer', label: 'Visor', icon: 'eye' },
  { id: 'models', label: 'Modelos', icon: 'folder' },
  { id: 'library', label: 'Biblioteca', icon: 'library' },
];

const LIVE_MODELS = [
  { user: 'luna', platform: 'Chaturbate', tone: 'rec', state: 'Grabando', detail: '01:12:08 · 1080p' },
  { user: 'mira', platform: 'Stripchat', tone: 'rec', state: 'Grabando', detail: '00:18:44 · 720p' },
  { user: 'vera', platform: 'AmateurTV', tone: 'online', state: 'En directo', detail: 'Esperando turno' },
  { user: 'noa', platform: 'CamSoda', tone: 'off', state: 'Sin conexión', detail: 'Visto por última vez hace 3 h' },
  { user: 'sol', platform: 'Stripchat', tone: 'paused', state: 'En pausa', detail: 'Reanudar desde el menú' },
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
  { file: 'luna-Chaturbate-2026-12-26T23_14_08+01_00.mp4', meta: '02:14:34 · 3.4 GB', tag: 'Favorito' },
  { file: 'mira-Stripchat-2026-12-26T21_02_17+01_00.mp4', meta: '00:48:12 · 1.1 GB', tag: 'Sin ver' },
  { file: 'nova-Chaturbate-2026-12-25T22_41_52+01_00.mp4', meta: '03:06:20 · 4.8 GB', tag: 'Clip guardado' },
  { file: 'vera-AmateurTV-2026-12-25T20_15_03+01_00.mp4', meta: '01:22:09 · 2.2 GB', tag: 'Etiquetado' },
];

const PLATFORMS = [
  {
    name: 'Chaturbate',
    sample: 'chaturbate.com/user',
    slug: 'chaturbate',
    body: 'Graba salas públicas con vídeo y audio. Los enlaces de directo de un solo uso se solicitan de nuevo para el visor sin interrumpir la captura.',
  },
  {
    name: 'Stripchat',
    sample: 'stripchat.com/user',
    slug: 'stripchat',
    body: 'Admite URL de sala localizadas como es.stripchat.com/user y /es/user, con selección de calidad y reconexión automática.',
  },
  {
    name: 'AmateurTV',
    sample: 'amateur.tv/es/user',
    slug: 'amateurtv',
    body: 'Descifra salas HLS SAMPLE-AES públicas y mantiene conectadas las salas EasyStream como una sola sesión, incluso cuando cambia la resolución.',
  },
  {
    name: 'CamSoda',
    sample: 'camsoda.com/user',
    slug: 'camsoda',
    body: 'Usa la API de directos de CamSoda e indica que las salas bloqueadas no se pueden grabar, con el motivo en el registro en lugar de un archivo dañado.',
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
            Hueco libre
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
        <h2>Resumen</h2>
        <span>De un vistazo</span>
      </div>
      <div className={styles.statGrid}>
        <div className={styles.stat}>
          <span>Grabando ahora</span>
          <strong>
            2 <em>/ 4</em>
          </strong>
          <small>En seguimiento</small>
        </div>
        <div className={styles.stat}>
          <span>Renderizando</span>
          <strong>42%</strong>
          <div className={styles.progress}>
            <i style={{ width: '42%' }} />
          </div>
          <small>nova · 00:38</small>
        </div>
        <div className={styles.stat}>
          <span>Modelos</span>
          <strong>4</strong>
          <small>2 en directo · 1 en pausa</small>
        </div>
        <div className={styles.stat}>
          <span>Espacio libre</span>
          <strong>182 GB</strong>
          <small>1 disco</small>
        </div>
      </div>
      <div className={styles.deckCols}>
        <section className={styles.deckSection}>
          <h3>Ahora en directo</h3>
          <ul className={styles.miniList}>
            <li>
              <span className={clsx(styles.stateDot, styles.stateRec)} />
              <div>
                <b>luna</b>
                <small>Chaturbate · grabando 01:12:08</small>
              </div>
            </li>
            <li>
              <span className={clsx(styles.stateDot, styles.stateRec)} />
              <div>
                <b>mira</b>
                <small>Stripchat · grabando 00:18:44</small>
              </div>
            </li>
            <li>
              <span className={clsx(styles.stateDot, styles.stateOnline)} />
              <div>
                <b>vera</b>
                <small>AmateurTV · en directo, esperando</small>
              </div>
            </li>
          </ul>
        </section>
        <section className={styles.deckSection}>
          <h3>Cola de renderizado</h3>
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
            <span>En cola</span>
          </div>
          <p className={styles.deckNote}>
            <b>Reciente:</b> noa · 00:56:10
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
        <h2>En directo</h2>
        <span>4 modelos · 2 grabando</span>
      </div>
      <div className={styles.deckFilters} aria-hidden="true">
        <span className={styles.deckFilterOn}>Todos</span>
        <span>Grabando</span>
        <span>En directo</span>
        <span>Sin conexión</span>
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
        <h2>Visor</h2>
        <span>6 de 9 cámaras</span>
      </div>
      <CameraGrid compact />
      <p className={styles.deckNote}>
        Audio en luna · Calidad Automática · La grabación continúa en segundo plano.
      </p>
    </>
  );
}

function ModelsPanel() {
  return (
    <>
      <div className={styles.deckHead}>
        <h2>Modelos</h2>
        <span>4 modelos · 2 en directo</span>
      </div>
      <div className={styles.deckSearchRow} aria-hidden="true">
        <Icon name="search" size={13} />
        <span>Buscar modelo o pegar un enlace</span>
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
        <h2>Biblioteca</h2>
        <span>128 vídeos · 92 GB</span>
      </div>
      <div className={styles.deckFilters} aria-hidden="true">
        <span className={styles.deckFilterOn}>Todo</span>
        <span>Continuar</span>
        <span>Sin ver</span>
        <span>Favoritos</span>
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
            En seguimiento <span className={styles.deckCount}>4</span>
          </div>
          <div className={styles.deckSearch} aria-hidden="true">
            <Icon name="search" size={12} />
            <span>Buscar</span>
            <kbd>Ctrl K</kbd>
          </div>
        </div>
        <div className={styles.deckBody}>
          <div
            className={styles.deckSide}
            role="tablist"
            aria-label="Vista previa del espacio de trabajo"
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
        Vista previa interactiva con datos ilustrativos. La aplicación real se conecta a su propio motor local.
      </p>
    </div>
  );
}

const DEMO_MODELS = [
  { user: 'model-0127', platform: 'Chaturbate', state: 'Grabando' },
  { user: 'model-0127', platform: 'Stripchat', state: 'En directo' },
  { user: 'model-0127', platform: 'AmateurTV', state: 'Sin conexión' },
  { user: 'model-0127', platform: 'CamSoda', state: 'En pausa' },
  { user: 'luna', platform: 'Chaturbate', state: 'Grabando' },
  { user: 'mira', platform: 'Stripchat', state: 'En directo' },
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
    status = `${matches.length} ${matches.length === 1 ? 'coincidencia exacta' : 'coincidencias exactas'} en ${parsed.platform} para ${parsed.user}`;
  } else if (text) {
    status = `${matches.length} ${matches.length === 1 ? 'modelo de ejemplo coincide' : 'modelos de ejemplo coinciden'} con “${text}”`;
  } else {
    status = `Los ${DEMO_MODELS.length} modelos de ejemplo`;
  }

  return (
    <div className={styles.demoPanel}>
      <label className={styles.demoLabel} htmlFor="home-link-search">
        Pega un enlace de sala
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
        <span>Prueba con un ejemplo</span>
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
          <li className={styles.demoEmpty}>Ningún modelo de ejemplo coincide con esta búsqueda.</li>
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
            <p className={styles.eyebrow}>Cada directo, guardado.</p>
            <h1>Grabador de directos open source</h1>
            <p className={styles.lead}>
              Un grabador de escritorio local para Chaturbate, Stripchat, AmateurTV y CamSoda.
              Vigila cuando no estás, graba desde el primer segmento y guarda el resultado en
              una biblioteca que es tuya.
            </p>
            <div className={styles.actions}>
              <Link
                className={clsx('button button--primary button--lg', styles.primary)}
                to="/docs/install"
              >
                Instalar StreamRecorder
              </Link>
              <Link
                className={clsx('button button--secondary button--lg', styles.secondary)}
                to="/docs/"
              >
                Leer la documentación
              </Link>
            </div>
            <p className={styles.heroNote}>
              Gratis y open source bajo GPL-3.0. Windows, macOS y Linux. Sin cuenta, sin nube
              y sin telemetría en la aplicación. StreamRecorderApp es un proyecto independiente,
              no afiliado a StreamRecorder.io.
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
          <h2>Una comprobación y un archivo.</h2>
          <p>
            StreamRecorder separa la vigilancia del renderizado. Una conexión caída cuesta
            segundos, no el programa entero.
          </p>
        </div>
        <ol className={styles.pipeline}>
          <li>
            <h3>Vigilar</h3>
            <p>
              El motor comprueba los modelos activados según tu programación y se activa
              cuando un directo empieza y es público.
            </p>
          </li>
          <li>
            <h3>Capturar</h3>
            <p>
              En salas HLS estándar, hilos de trabajo descargan listas y segmentos con una
              sesión HTTP con huella de navegador, validan cada segmento y lo escriben en disco;
              ffmpeg se encarga de la captura HLS de AmateurTV. Si el directo se bloquea, el
              motor se reconecta y conserva la grabación.
            </p>
          </li>
          <li>
            <h3>Finalizar</h3>
            <p>
              Cuando termina el programa, los segmentos se unen sin recodificar o se
              recodifican con tu GPU o CPU. Detener la vigilancia deja en marcha los
              renderizados en cola.
            </p>
          </li>
          <li>
            <h3>Archivar</h3>
            <p>
              El MP4 recibe un nombre a partir de la plantilla que elijas y aparece en la
              Biblioteca con miniaturas, etiquetas, clips, estadísticas y limpieza automática.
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
            <h2>Nueve cámaras. Una cuadrícula silenciosa.</h2>
            <p>
              La sección Visor está junto a la lista de grabaciones, así puedes ver los
              directos mientras las capturas siguen funcionando en segundo plano.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Hasta nueve directos en una cuadrícula, con conjuntos de cámaras guardados.</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Arrastra los mosaicos para reordenarlos; las teclas 1–9 dirigen el audio al mosaico que elijas.</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>
                  Las listas de reproducción de vídeo y audio separadas se mantienen
                  sincronizadas, con un selector de calidad por mosaico.
                </span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Reintenta un enlace caído sin tocar la grabación en curso.</span>
              </li>
            </ul>
            <Link className={styles.textLink} to="/docs/live-viewer">
              Leer la guía del visor
            </Link>
          </div>
          <figure className={styles.viewerFigure}>
            <div className={styles.figureBar}>
              <span>Visor</span>
              <span>6 de 9 cámaras</span>
            </div>
            <CameraGrid />
            <figcaption>
              Diagrama de diseño. Los directos sustituyen las iniciales; la grabación escribe
              el archivo real.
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
            <h2>Pega el enlace de la sala. Encuentra el modelo.</h2>
            <p>
              Cuando el mismo nombre de usuario existe en varias plataformas, una URL de sala
              pegada filtra el modelo exacto de esa plataforma. Funciona en En directo,
              Modelos, Visor, Estadísticas, Biblioteca y la paleta Ctrl+K.
            </p>
            <p className={styles.smallNote}>
              Acepta enlaces con o sin https://, barras finales, subdominios de idioma como
              es.stripchat.com/user y rutas de idioma como /es/user.
            </p>
            <Link className={styles.textLink} to="/docs/workspace#search-and-the-command-palette">
              Ver todos los campos de búsqueda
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
          <h2>Una biblioteca que sigue siendo tuya.</h2>
          <p>
            StreamRecorder lee tu carpeta de grabaciones en lugar de esconder archivos en una
            base de datos. Los metadatos viven en pequeños archivos JSON en tu carpeta de
            datos, así que mover los vídeos conserva tu organización.
          </p>
        </div>
        <div className={styles.libraryLayout}>
          <div className={styles.libraryViews}>
            <h3>Vistas</h3>
            <ul>
              <li>Todo</li>
              <li>Continuar viendo</li>
              <li>Sin ver</li>
              <li>Favoritos</li>
              <li>Vídeos basura</li>
              <li>Listas de reproducción</li>
              <li>Modelos</li>
            </ul>
          </div>
          <div className={styles.libraryFeatures}>
            <div>
              <h3>Recortar y guardar</h3>
              <p>
                Marca el inicio y el final con el teclado y guarda un clip sin
                recodificar. El original queda intacto.
              </p>
            </div>
            <div>
              <h3>Comprimir vídeos antiguos</h3>
              <p>
                Recodifica los archivos seleccionados con GPU o CPU y sustitúyelos solo cuando
                el nuevo archivo sea más pequeño y conserve la misma duración.
              </p>
            </div>
            <div>
              <h3>Estadísticas sin conjeturas</h3>
              <p>
                Tiempo grabado por hora y día de la semana, modelos principales, última
                grabación y totales de almacenamiento, calculados a partir de tu biblioteca.
              </p>
            </div>
            <div>
              <h3>Limpieza con protección</h3>
              <p>
                Borra por antigüedad o según el límite de tamaño por modelo. La limpieza
                conoce las grabaciones que gestiona y los favoritos nunca se borran.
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
          <h2>Conserva el directo o hazlo más pequeño.</h2>
          <p>
            Termina cada sesión como quieras. El modo de copia es el predeterminado porque es
            instantáneo y sin pérdida; la recodificación está ahí cuando el espacio en disco
            importa más.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Unir sin recodificar</h3>
            <p>
              Une segmentos sin decodificarlos. Es rápido, conserva el códec y la calidad
              originales y funciona en cualquier equipo sin GPU.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Sin pérdida y casi instantáneo</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Corrige reinicios de marca de tiempo y huecos coherentes</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Predeterminado para la mayoría de grabaciones</span>
              </li>
            </ul>
          </article>
          <article>
            <h3>Recodificar con GPU o CPU</h3>
            <p>
              Codifica un nuevo vídeo H.264, HEVC o AV1 con NVIDIA NVENC, AMD AMF, Intel
              Quick Sync, Linux VA-API o macOS VideoToolbox, con vuelta a codificadores de
              CPU cuando no hay ningún codificador por hardware disponible.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" size={16} />
                <span>Archivos más pequeños en HEVC o AV1</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Marca de agua opcional y ajustes por modelo</span>
              </li>
              <li>
                <Icon name="check" size={16} />
                <span>Decodificación por GPU cuando esté disponible</span>
              </li>
            </ul>
          </article>
        </div>
        <div className={styles.filenameStrip}>
          <span>Nombre del vídeo final</span>
          <code>{'{model_username}-{platform}-{DateTime}.mp4'}</code>
          <span className={styles.filenameNote}>
            Las plantillas personalizadas, el intervalo de unión, la marca de agua y las
            anulaciones por modelo están en la{' '}
            <Link to="/docs/rendering">guía de renderizado</Link>.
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
          <h2>Cuatro plataformas, grabadas correctamente.</h2>
          <p>
            Cada adaptador gestiona su propio formato de directo, URL con prefijo de idioma y
            modos de fallo. Solo salas públicas.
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
              <Link to={`/docs/record-${platform.slug}`}>Guía de la plataforma</Link>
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
          <h2>Guías, comparativas y páginas de confianza.</h2>
          <p>
            Ayuda práctica para problemas habituales de grabación, comparativas honestas con
            otras herramientas y los datos de privacidad, descargas y uso responsable.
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
            <h2>Se ejecuta en tu máquina.</h2>
            <p>
              Los modelos, ajustes, registros y vídeos permanecen en las carpetas que elijas.
              La aplicación no tiene cuenta, ni servicio en la nube, ni telemetría; esta web
              usa GoatCounter sin cookies.
            </p>
            <Link className={styles.darkLink} to="/docs/privacy">
              Leer privacidad y flujo de datos
            </Link>
          </div>
          <ul className={styles.localList}>
            <li>
              <strong>Motor local</strong>
              <span>
                Un motor Python en 127.0.0.1; la aplicación de escritorio es un cliente Tauri
                en Windows, macOS y Linux.
              </span>
            </li>
            <li>
              <strong>Open source</strong>
              <span>
                Código GPL-3.0, instaladores precompilados y una configuración Docker sin
                interfaz para un servidor.
              </span>
            </li>
            <li>
              <strong>Inglés y español</strong>
              <span>
                La interfaz, los registros del motor, las notificaciones, el menú de la
                bandeja y las notas de actualización siguen el idioma que elijas.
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
            <h2>Instálalo. Añade una sala. Déjalo vigilando.</h2>
            <p>
              Instaladores precompilados para Windows, macOS y Linux, además de la
              documentación completa para sincronizar modelos entre máquinas y ejecutar el
              motor sin interfaz.
            </p>
          </div>
          <div className={styles.closeActions}>
            <Link
              className={clsx('button button--primary button--lg', styles.primary)}
              to="/docs/install"
            >
              Instalar StreamRecorder
            </Link>
            <Link
              className={clsx('button button--secondary button--lg', styles.secondary)}
              href={`${REPO}/releases/latest`}
            >
              Última versión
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
      title="StreamRecorderApp - Grabador open source de directos"
      description="StreamRecorderApp es una app de escritorio gratuita y open source que graba directos públicos de Chaturbate, Stripchat, AmateurTV y CamSoda en local."
    >
      <Head>
        <meta
          name="keywords"
          content="grabador de directos, grabar directos, StreamRecorderApp, StreamRecorder, Chaturbate, Stripchat, AmateurTV, CamSoda, open source, self-hosted, local, Windows, macOS, Linux"
        />
        <meta
          property="og:image:alt"
          content="StreamRecorderApp - grabador de directos open source para Chaturbate, Stripchat, AmateurTV y CamSoda"
        />
        <meta
          name="twitter:image:alt"
          content="StreamRecorderApp - grabador de directos open source para Chaturbate, Stripchat, AmateurTV y CamSoda"
        />
        <script type="application/ld+json">{JSON.stringify(homeStructuredData('es'))}</script>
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
            <LegalNotice locale="es" />
          </div>
        </section>
      </main>
    </Layout>
  );
}

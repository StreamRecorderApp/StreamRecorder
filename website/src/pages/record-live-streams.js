import React from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import Layout from '@theme/Layout';
import LegalNotice from '@site/src/components/LegalNotice';
import { landingStructuredData } from '@site/src/data/seo';
import styles from './index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

const FAQ = [
  {
    q: 'Which platforms can StreamRecorder record?',
    a: 'Chaturbate, Stripchat, AmateurTV and CamSoda. It records public live streams: no account, no cloud and no telemetry in the app.',
  },
  {
    q: 'Is this the same as StreamRecorder.io?',
    a: 'No. StreamRecorderApp is an independent open-source desktop project and is not affiliated with StreamRecorder.io, a separate cloud recording service.',
  },
  {
    q: 'Is it legal to record a public stream?',
    a: 'Public access is not permission to record. Automated recording may violate platform terms and creators’ rights. Use StreamRecorderApp only for content you are allowed to record, respect each platform’s terms and the law where you live. 18+.',
  },
  {
    q: 'Where are the recordings saved?',
    a: 'In a folder you choose. Each model gets its own folder by default, and every session becomes a clean MP4 named after the model, the platform and the date.',
  },
  {
    q: 'Does it work without a GPU?',
    a: 'Yes. The final video is merged without re-encoding by default, which is lossless and needs no GPU. GPU re-encoding (NVENC, AMD AMF, Intel Quick Sync, VA-API or VideoToolbox, with CPU fallback) is optional for smaller files in H.264, HEVC or AV1.',
  },
  {
    q: 'Can I watch while it records?',
    a: 'Yes. The Viewer section plays up to nine live streams at once in a grid, with saved camera sets, drag-to-reorder tiles and a quality selector. The recording keeps running in the background.',
  },
  {
    q: 'Does it work in English and Spanish?',
    a: 'Yes. The interface, engine logs, notifications, tray menu and release notes follow the language you choose: Spanish or English.',
  },
  {
    q: 'Is it free?',
    a: 'Yes. StreamRecorder is open source under GPL-3.0. Installers for Windows, macOS and Linux are on GitHub Releases.',
  },
];

const PLATFORM_ROWS = [
  ['Chaturbate', 'Public rooms, video and sound'],
  ['Stripchat', 'Localized URLs and quality selection'],
  ['AmateurTV', 'SAMPLE-AES and EasyStream rooms'],
  ['CamSoda', 'Stream API with clear 403 reporting'],
];

const TILES = ['luna', 'mira', 'sol', 'vera', 'iris', 'noa', null, null, null];

function Icon({ name, size = 16 }) {
  const paths = {
    check: <path d="m5 12.5 4.4 4.3L19 7" />,
    speaker: (
      <>
        <path d="M4 9.5h3L11.5 5.7v12.6L7 14.5H4z" />
        <path d="M15.5 8.6a4.8 4.8 0 0 1 0 6.8" />
      </>
    ),
  };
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
      {paths[name]}
    </svg>
  );
}

function Hero() {
  return (
    <header className={styles.heroSimple}>
      <div className={styles.container}>
        <div className={styles.heroSimpleInner}>
          <div className={styles.heroCopy}>
            <p className={styles.eyebrow}>StreamRecorderApp · Automated recording</p>
            <h1>Record Chaturbate, Stripchat, AmateurTV &amp; CamSoda</h1>
            <p className={styles.lead}>
              StreamRecorder by StreamRecorderApp watches the Chaturbate, Stripchat, AmateurTV
              and CamSoda models you follow and records them when they go live. You get clean
              MP4 files, a local library, a nine-camera viewer and the Ledger workspace. No
              account, no cloud and no telemetry in the app.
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
                href={`${REPO}/releases/latest`}
              >
                Download the latest release
              </Link>
            </div>
            <p className={styles.heroNote}>
              Windows, macOS and Linux. Free and open source under GPL-3.0. Independent
              project, not affiliated with StreamRecorder.io.
            </p>
          </div>
          <div className={styles.seoPanel}>
            <div className={styles.figureBar}>
              <span>Supported rooms</span>
              <span>4 platforms</span>
            </div>
            <div className={styles.seoRows}>
              {PLATFORM_ROWS.map(([name, detail]) => (
                <div key={name}>
                  <b>{name}</b>
                  <span>{detail}</span>
                </div>
              ))}
            </div>
            <p className={styles.seoPanelNote}>
              Public rooms only. One MP4 per session, named by model, platform and date.
            </p>
          </div>
        </div>
      </div>
    </header>
  );
}

function HowItWorks() {
  const steps = [
    [
      'Add the models you follow',
      'Paste a room link or type a username, or paste a link into search to find that exact model on its platform.',
    ],
    [
      'Leave it watching',
      'The engine checks on your schedule, records in segments and survives stalls and restarts. Renders keep working when watching is stopped.',
    ],
    [
      'Open the library',
      'Every session becomes an MP4 named after the model and date, ready to play, clip, tag or clean up.',
    ],
  ];
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Three steps, then it runs.</h2>
          <p>
            The desktop app is a local client for a Python engine. Recording, merging and
            library metadata all stay on your machine.
          </p>
        </div>
        <ol className={clsx(styles.pipeline, styles.stepsThree)}>
          {steps.map(([title, body]) => (
            <li key={title}>
              <h3>{title}</h3>
              <p>{body}</p>
            </li>
          ))}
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
            <h2>Watch while it records.</h2>
            <p>
              The Viewer section sits beside the recording list. Open up to nine live streams
              in a grid while the engine keeps writing the real MP4 in the background.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Saved camera sets and drag-to-reorder tiles.</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Keys 1–9 route audio; quality selector per tile.</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Separate audio and video playlists stay in sync.</span>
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
            <div className={styles.camGrid} aria-hidden="true">
              {TILES.map((name, index) =>
                name ? (
                  <div
                    key={name}
                    className={clsx(styles.camTile, index === 0 && styles.camTileSelected)}
                  >
                    <div className={styles.camTop}>
                      <span className={styles.camLive} />
                      <span>{index % 2 ? 'Stripchat' : 'Chaturbate'}</span>
                    </div>
                    <div className={styles.camInitials}>{name.slice(0, 2).toUpperCase()}</div>
                    <div className={styles.camBottom}>
                      <span>{name}</span>
                      {index === 0 && <Icon name="speaker" size={12} />}
                    </div>
                  </div>
                ) : (
                  <div key={`empty-${index}`} className={styles.camEmpty}>
                    Open slot
                  </div>
                ),
              )}
            </div>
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

function RenderSection() {
  return (
    <section className={clsx(styles.section, styles.bandSurface)}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>What happens when a show ends.</h2>
          <p>
            Copy mode joins the fragments as they arrived. Re-encoding is optional and uses
            the best hardware encoder available, with CPU fallback.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Merge without re-encoding</h3>
            <p>
              Fast, lossless and works on any machine with no GPU. Keeps the original codec
              and quality.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Default for most recordings</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Fixes timestamp resets and coherent gaps</span>
              </li>
            </ul>
          </article>
          <article>
            <h3>Re-encode with GPU or CPU</h3>
            <p>
              Smaller files in H.264, HEVC or AV1 with NVENC, AMF, Quick Sync, VA-API or
              VideoToolbox, falling back to CPU encoders when needed.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Optional watermark and per-model overrides</span>
              </li>
              <li>
                <Icon name="check" />
                <span>GPU decoding when available</span>
              </li>
            </ul>
          </article>
        </div>
        <div className={styles.filenameStrip}>
          <span>Final video name</span>
          <code>{'{model_username}-{platform}-{DateTime}.mp4'}</code>
          <span className={styles.filenameNote}>
            More details in the <Link to="/docs/rendering">rendering guide</Link>.
          </span>
        </div>
      </div>
    </section>
  );
}

function RunAnywhereSection() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Desktop app or headless engine.</h2>
          <p>
            Use the native app for the Ledger workspace, the tray icon and automatic updates,
            or run the same engine on a server and open the panel in a browser.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Desktop app</h3>
            <p>
              Tauri + Svelte client for Windows, macOS and Linux. It starts the engine as a
              sidecar, manages notifications and updates, and keeps models and settings in
              your user data folder.
            </p>
            <Link className={styles.textLink} to="/docs/install">
              Install the desktop app
            </Link>
          </article>
          <article>
            <h3>Headless engine</h3>
            <p>
              The Python engine exposes a local HTTP API and serves the full panel from a
              single process. The repository includes a Dockerfile and docker-compose.yml
              for a server with hardware acceleration support.
            </p>
            <Link className={styles.textLink} to="/docs/server">
              Run it on a server
            </Link>
          </article>
        </div>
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
            <h2>Private by default.</h2>
            <p>
              No account, no cloud service and no telemetry in the app. Models, settings, logs
              and recordings stay in folders you choose on your own machine. This docs site
              uses cookieless GoatCounter analytics.
            </p>
            <Link className={styles.darkLink} to="/docs/privacy">
              Read the privacy and data-flow notes
            </Link>
            <br />
            <Link className={styles.darkLink} to="/docs/verify">
              Verify downloads
            </Link>
          </div>
          <ul className={styles.localList}>
            <li>
              <strong>Your files</strong>
              <span>
                Videos remain plain MP4 files in your recordings folder; library metadata is
                small JSON files you can back up.
              </span>
            </li>
            <li>
              <strong>Open source</strong>
              <span>
                GPL-3.0 source and prebuilt installers. The engine runs locally on
                127.0.0.1.
              </span>
            </li>
            <li>
              <strong>English and Spanish</strong>
              <span>
                Interface, logs, notifications, tray menu and update notes follow the chosen
                language.
              </span>
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}

function FaqSection() {
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Before you install.</h2>
          <p>
            The short answers. The full reference covers recording, rendering, settings and
            platform details.
          </p>
        </div>
        <ul className={styles.faqList}>
          {FAQ.map(({ q, a }) => (
            <li key={q}>
              <h3>{q}</h3>
              <p>{a}</p>
            </li>
          ))}
        </ul>
        <p className={styles.relatedLinks}>
          Read the full <Link to="/docs/responsible-use">responsible recording guide</Link>, the{' '}
          <Link to="/docs/compare/streamrecorder-vs-streamrecorder-io">
            factual comparison with StreamRecorder.io
          </Link>{' '}
          and <Link to="/docs/privacy">privacy and data flow</Link>.
        </p>
      </div>
    </section>
  );
}

export default function RecordLiveStreams() {
  return (
    <Layout
      title="Record Chaturbate, Stripchat, AmateurTV & CamSoda"
      description="Free, open-source app that records public Chaturbate, Stripchat, AmateurTV and CamSoda live streams into MP4 files in a local library."
    >
      <Head>
        <script type="application/ld+json">
          {JSON.stringify(landingStructuredData('en', FAQ))}
        </script>
      </Head>
      <Hero />
      <main>
        <HowItWorks />
        <ViewerSection />
        <RenderSection />
        <RunAnywhereSection />
        <LocalBand />
        <FaqSection />
        <section className={styles.legalSection}>
          <div className={styles.container}>
            <LegalNotice locale="en" />
          </div>
        </section>
        <section className={styles.section}>
          <div className={styles.container}>
            <div className={styles.closeInner}>
              <div>
                <h2>Install it, add a model, press start.</h2>
                <p>Windows, macOS and Linux. No account, no cloud and no telemetry in the app.</p>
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
                  href={REPO}
                >
                  View on GitHub
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>
    </Layout>
  );
}

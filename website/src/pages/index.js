import React from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import useBaseUrl from '@docusaurus/useBaseUrl';
import Layout from '@theme/Layout';
import styles from './index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';
const SHOWREEL =
  'https://github.com/user-attachments/assets/0486aa81-b9b9-45ba-934d-5c8421a095df';

const STRUCTURED_DATA = {
  '@context': 'https://schema.org',
  '@type': 'SoftwareApplication',
  name: 'StreamRecorder',
  url: 'https://streamrecorderapp.github.io/StreamRecorder/',
  downloadUrl: `${REPO}/releases/latest`,
  applicationCategory: 'MultimediaApplication',
  operatingSystem: 'Windows, macOS, Linux',
  description:
    'Open-source desktop app that records live streams from Chaturbate, Stripchat, AmateurTV and CamSoda, with a multi-camera live viewer, a local library and GPU rendering.',
  license: 'https://www.gnu.org/licenses/gpl-3.0.html',
  offers: {
    '@type': 'Offer',
    price: '0',
    priceCurrency: 'USD',
  },
  author: {
    '@type': 'Organization',
    name: 'StreamRecorderApp',
    url: 'https://github.com/StreamRecorderApp',
  },
};

const platforms = ['Chaturbate', 'Stripchat', 'AmateurTV', 'CamSoda'];

function Icon({ name }) {
  const common = {
    width: 22,
    height: 22,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.7,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
  };

  const paths = {
    eye: (
      <>
        <path d="M2.2 12s3.6-6.4 9.8-6.4S21.8 12 21.8 12s-3.6 6.4-9.8 6.4S2.2 12 2.2 12Z" />
        <circle cx="12" cy="12" r="2.7" />
      </>
    ),
    record: (
      <>
        <circle cx="12" cy="12" r="8.2" />
        <circle cx="12" cy="12" r="3.4" fill="currentColor" stroke="none" />
      </>
    ),
    chip: (
      <>
        <rect x="6.5" y="6.5" width="11" height="11" rx="2.4" />
        <path d="M9.8 3.5v3M14.2 3.5v3M9.8 17.5v3M14.2 17.5v3M3.5 9.8h3M3.5 14.2h3M17.5 9.8h3M17.5 14.2h3" />
      </>
    ),
    grid: (
      <>
        <rect x="3.5" y="3.5" width="7.2" height="7.2" rx="1.6" />
        <rect x="13.3" y="3.5" width="7.2" height="7.2" rx="1.6" />
        <rect x="3.5" y="13.3" width="7.2" height="7.2" rx="1.6" />
        <rect x="13.3" y="13.3" width="7.2" height="7.2" rx="1.6" />
      </>
    ),
    library: (
      <>
        <path d="M4 5.5h6.2v14H4zM14 5.5h6.2v14H14z" />
        <path d="M4 9.2h6.2M14 9.2h6.2" />
      </>
    ),
    refresh: (
      <>
        <path d="M20 11.2A8.1 8.1 0 0 0 5.6 6.7L3.8 8.5" />
        <path d="M4 4.6v3.9h3.9" />
        <path d="M4 12.8a8.1 8.1 0 0 0 14.4 4.5l1.8-1.8" />
        <path d="M20 19.4v-3.9h-3.9" />
      </>
    ),
  };

  return <svg {...common}>{paths[name]}</svg>;
}

const features = [
  {
    icon: 'eye',
    title: 'Watches around the clock',
    body: 'Add a room once. StreamRecorder checks your models on a schedule and starts recording when they go live and public.',
  },
  {
    icon: 'record',
    title: 'Records from second one',
    body: 'The stream is saved in segments as it arrives, so a crash or a network drop does not throw away what was already recorded.',
  },
  {
    icon: 'chip',
    title: 'Renders with your GPU',
    body: 'Join the fragments without re-encoding for a lossless, instant MP4, or re-encode with H.264, HEVC and AV1 using NVENC, AMF, Quick Sync, VA-API or VideoToolbox, with CPU fallback.',
  },
  {
    icon: 'grid',
    title: 'Live viewer, four at once',
    body: 'Watch up to four streams in a grid while recordings continue in the background. Chaturbate audio included.',
  },
  {
    icon: 'library',
    title: 'A library that stays organized',
    body: 'Thumbnails, clips, favorites, playlists, resume points, stats and automatic cleanup that never touches favorites.',
  },
  {
    icon: 'refresh',
    title: 'Updates itself',
    body: 'Stable and beta channels, signed updates and one-click install on Windows, macOS and Linux.',
  },
];

function Feature({ icon, title, children }) {
  return (
    <article className={styles.feature}>
      <div className={styles.featureIcon}>
        <Icon name={icon} />
      </div>
      <h3>{title}</h3>
      <p>{children}</p>
    </article>
  );
}

function Hero() {
  const poster = useBaseUrl('/img/showreel-poster.jpg');

  return (
    <header className={styles.hero}>
      <div className={styles.heroGrid} />
      <div className={styles.glowA} />
      <div className={styles.glowB} />
      <div className="container">
        <div className={styles.heroInner}>
          <div className={styles.heroCopy}>
            <span className={styles.eyebrow}>
              <span className={styles.pulse} />
              Open source · GPL-3.0
            </span>
            <h1>
              Every live stream,
              <br />
              <span>kept.</span>
            </h1>
            <p className={styles.lead}>
              StreamRecorder watches the models you choose, records when they go live,
              and turns the fragments into clean MP4 files. Windows, macOS and Linux.
            </p>
            <div className={styles.actions}>
              <Link className={clsx('button button--primary button--lg', styles.primary)} to="/docs/">
                Get started
              </Link>
              <Link className={clsx('button button--secondary button--lg', styles.secondary)} href={REPO}>
                View on GitHub
              </Link>
            </div>
            <div className={styles.platforms}>
              <span>Works with</span>
              {platforms.map((platform) => (
                <span className={styles.platform} key={platform}>
                  {platform}
                </span>
              ))}
            </div>
          </div>

          <div className={styles.heroMedia}>
            <div className={styles.videoFrame}>
              <div className={styles.videoChrome}>
                <span className={styles.chromeDot} />
                <span className={styles.chromeDot} />
                <span className={styles.chromeDot} />
                <span className={styles.chromeLabel}>StreamRecorder — 53 s tour</span>
              </div>
              <video
                className={styles.video}
                src={SHOWREEL}
                poster={poster}
                autoPlay
                muted
                loop
                playsInline
                controls
                preload="metadata"
                aria-label="StreamRecorder showreel"
              >
                <source src={SHOWREEL} type="video/mp4" />
                <a href={SHOWREEL}>Watch the StreamRecorder showreel</a>
              </video>
            </div>
            <p className={styles.videoCaption}>
              A 53-second tour: watching, recording, rendering, the live viewer and the library.
            </p>
          </div>
        </div>
      </div>
    </header>
  );
}

function Steps() {
  return (
    <section className={styles.section}>
      <div className="container">
        <div className={styles.sectionHead}>
          <span className={styles.kicker}>How it works</span>
          <h2>From live to library, without babysitting it.</h2>
          <p>Three steps. After that, StreamRecorder keeps working in the background.</p>
        </div>
        <div className={styles.steps}>
          <div className={styles.step}>
            <span className={styles.stepNumber}>01</span>
            <h3>Add your models</h3>
            <p>
              Paste a room link or type a username. Choose a platform, set a priority and
              turn notifications on for the models you care about.
            </p>
          </div>
          <div className={styles.step}>
            <span className={styles.stepNumber}>02</span>
            <h3>Leave it watching</h3>
            <p>
              The engine checks for live streams, records in segments and survives stalls,
              restarts and power cuts. Watching can be stopped without stopping renders.
            </p>
          </div>
          <div className={styles.step}>
            <span className={styles.stepNumber}>03</span>
            <h3>Open the library</h3>
            <p>
              Videos are merged into MP4, named by model and date, and ready to play, clip,
              favorite, add to a playlist or clean up automatically.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

function PlatformStrip() {
  return (
    <section className={styles.platformStrip}>
      <div className="container">
        <div className={styles.platformStripInner}>
          <div>
            <span className={styles.kicker}>Supported platforms</span>
            <h2>One recorder for the rooms you follow.</h2>
          </div>
          <div className={styles.platformList}>
            {platforms.map((platform) => (
              <span key={platform} className={styles.platformLarge}>
                {platform}
              </span>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function CallToAction() {
  return (
    <section className={styles.section}>
      <div className="container">
        <div className={styles.cta}>
          <div>
            <span className={styles.kicker}>Ready when you are</span>
            <h2>Install it, add a model, press start.</h2>
            <p>Prebuilt installers for all three platforms. No account, no cloud, no telemetry.</p>
          </div>
          <div className={styles.ctaActions}>
            <Link className={clsx('button button--primary button--lg', styles.primary)} to="/docs/install">
              Install StreamRecorder
            </Link>
            <Link className={clsx('button button--secondary button--lg', styles.secondary)} href={`${REPO}/releases/latest`}>
              Latest release
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

export default function Home() {
  const { siteConfig } = useDocusaurusContext();
  return (
    <Layout
      title="Every live stream, kept."
      description={siteConfig.tagline}
    >
      <Head>
        <script type="application/ld+json">{JSON.stringify(STRUCTURED_DATA)}</script>
      </Head>
      <Hero />
      <main>
        <section className={styles.section}>
          <div className="container">
            <div className={styles.sectionHead}>
              <span className={styles.kicker}>What it does</span>
              <h2>Built for long recordings and short attention spans.</h2>
              <p>
                A recorder first, with the tools you need to actually find and watch what you saved.
              </p>
            </div>
            <div className={styles.features}>
              {features.map((feature) => (
                <Feature key={feature.title} icon={feature.icon} title={feature.title}>
                  {feature.body}
                </Feature>
              ))}
            </div>
          </div>
        </section>
        <Steps />
        <PlatformStrip />
        <CallToAction />
      </main>
    </Layout>
  );
}

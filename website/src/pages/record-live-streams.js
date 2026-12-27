import React from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import Layout from '@theme/Layout';
import useBaseUrl from '@docusaurus/useBaseUrl';
import styles from './index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

const FAQ = [
  {
    q: 'Which platforms can StreamRecorder record?',
    a: 'Chaturbate, Stripchat, AmateurTV and CamSoda. It records public live streams: no account, no cloud and no telemetry.',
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

const STRUCTURED_DATA = {
  '@context': 'https://schema.org',
  '@graph': [
    {
      '@type': 'SoftwareApplication',
      name: 'StreamRecorder',
      url: 'https://streamrecorderapp.github.io/StreamRecorder/record-live-streams',
      downloadUrl: `${REPO}/releases/latest`,
      applicationCategory: 'MultimediaApplication',
      operatingSystem: 'Windows, macOS, Linux',
      description:
        'Free open-source app that automatically records public live streams from Chaturbate, Stripchat, AmateurTV and CamSoda and saves them as MP4.',
      license: 'https://www.gnu.org/licenses/gpl-3.0.html',
      offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
    },
    {
      '@type': 'FAQPage',
      mainEntity: FAQ.map(({ q, a }) => ({
        '@type': 'Question',
        name: q,
        acceptedAnswer: { '@type': 'Answer', text: a },
      })),
    },
  ],
};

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
              Free · Open source · GPL-3.0
            </span>
            <h1>
              Record live cam streams
              <br />
              <span>automatically.</span>
            </h1>
            <p className={styles.lead}>
              StreamRecorder watches the Chaturbate, Stripchat, AmateurTV and CamSoda models you
              follow and records them when they go live. You get clean MP4 files, a local library,
              a nine-camera live viewer and the new Ledger workspace. No account, no cloud, no telemetry.
            </p>
            <div className={styles.actions}>
              <Link className={clsx('button button--primary button--lg', styles.primary)} to="/docs/install">
                Install StreamRecorder
              </Link>
              <Link className={clsx('button button--secondary button--lg', styles.secondary)} href={`${REPO}/releases/latest`}>
                Download the latest release
              </Link>
            </div>
            <div className={styles.platforms}>
              <span>Works with</span>
              {['Chaturbate', 'Stripchat', 'AmateurTV', 'CamSoda'].map((platform) => (
                <span className={styles.platform} key={platform}>{platform}</span>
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
                src="https://github.com/user-attachments/assets/0486aa81-b9b9-45ba-934d-5c8421a095df"
                poster={poster}
                autoPlay
                muted
                loop
                playsInline
                controls
                preload="metadata"
                aria-label="StreamRecorder showreel"
              />
            </div>
            <p className={styles.videoCaption}>
              Watching, recording, rendering, the live viewer and the library, in under a minute.
            </p>
          </div>
        </div>
      </div>
    </header>
  );
}

function HowItWorks() {
  const steps = [
    ['Add the models you follow', 'Paste a room link or type a username, or paste a link into search to find that exact model on its platform.'],
    ['Leave it watching', 'The engine checks on your schedule, records in segments and survives stalls and restarts.'],
    ['Open the library', 'Every session becomes an MP4 named after the model and date, ready to play, clip, tag or clean up.'],
  ];
  return (
    <section className={styles.section}>
      <div className="container">
        <div className={styles.sectionHead}>
          <span className={styles.kicker}>How it works</span>
          <h2>Three steps, then it runs in the background.</h2>
        </div>
        <div className={styles.steps}>
          {steps.map(([title, body], i) => (
            <div className={styles.step} key={title}>
              <span className={styles.stepNumber}>{String(i + 1).padStart(2, '0')}</span>
              <h3>{title}</h3>
              <p>{body}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function FaqSection() {
  return (
    <section className={styles.section}>
      <div className="container">
        <div className={styles.sectionHead}>
          <span className={styles.kicker}>Questions</span>
          <h2>Before you install.</h2>
        </div>
        <div className={styles.steps}>
          {FAQ.map(({ q, a }) => (
            <div className={styles.step} key={q}>
              <h3>{q}</h3>
              <p>{a}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

export default function RecordLiveStreams() {
  return (
    <Layout
      title="Record Chaturbate, Stripchat and AmateurTV live streams"
      description="Free open-source app that automatically records public live streams from Chaturbate, Stripchat, AmateurTV and CamSoda as MP4 files, with a local library and a player."
    >
      <Head>
        <script type="application/ld+json">{JSON.stringify(STRUCTURED_DATA)}</script>
      </Head>
      <Hero />
      <main>
        <HowItWorks />
        <FaqSection />
        <section className={styles.section}>
          <div className="container">
            <div className={styles.cta}>
              <div>
                <span className={styles.kicker}>Ready when you are</span>
                <h2>Install it, add a model, press start.</h2>
                <p>Windows, macOS and Linux. No account, no cloud, no telemetry.</p>
              </div>
              <div className={styles.ctaActions}>
                <Link className={clsx('button button--primary button--lg', styles.primary)} to="/docs/install">
                  Install StreamRecorder
                </Link>
                <Link className={clsx('button button--secondary button--lg', styles.secondary)} href={REPO}>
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

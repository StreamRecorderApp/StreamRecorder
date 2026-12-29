import React from 'react';
import clsx from 'clsx';
import Link from '@docusaurus/Link';
import Head from '@docusaurus/Head';
import Layout from '@theme/Layout';
import LegalNotice from '@site/src/components/LegalNotice';
import { landingStructuredData } from '@site/src/data/seo';
import styles from '@site/src/pages/index.module.css';

const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

const FAQ = [
  {
    q: '¿Qué plataformas puede grabar StreamRecorder?',
    a: 'Chaturbate, Stripchat, AmateurTV y CamSoda. Graba directos públicos: sin cuenta, sin nube y sin telemetría en la aplicación.',
  },
  {
    q: '¿Es lo mismo que StreamRecorder.io?',
    a: 'No. StreamRecorderApp es un proyecto de escritorio open source independiente y no está afiliado a StreamRecorder.io, un servicio de grabación en la nube distinto.',
  },
  {
    q: '¿Es legal grabar un directo público?',
    a: 'Que un directo sea público no da permiso para grabarlo. La grabación automatizada puede incumplir los términos de las plataformas y los derechos de las creadoras. Usa StreamRecorderApp solo con contenido que tengas permiso para grabar, respeta los términos de cada plataforma y la ley de tu país. 18+.',
  },
  {
    q: '¿Dónde se guardan las grabaciones?',
    a: 'En una carpeta que elijas. Cada modelo tiene su propia carpeta de forma predeterminada y cada sesión se convierte en un MP4 limpio con el nombre del modelo, la plataforma y la fecha.',
  },
  {
    q: '¿Funciona sin GPU?',
    a: 'Sí. El vídeo final se une sin recodificar de forma predeterminada, lo que es sin pérdida y no necesita GPU. La recodificación por GPU (NVENC, AMD AMF, Intel Quick Sync, VA-API o VideoToolbox, con alternativa por CPU) es opcional para obtener archivos más pequeños en H.264, HEVC o AV1.',
  },
  {
    q: '¿Puedo ver mientras graba?',
    a: 'Sí. La sección Visor reproduce hasta nueve directos a la vez en una cuadrícula, con conjuntos de cámaras guardados, mosaicos que se reordenan arrastrando y un selector de calidad. La grabación sigue funcionando en segundo plano.',
  },
  {
    q: '¿Funciona en inglés y español?',
    a: 'Sí. La interfaz, los registros del motor, las notificaciones, el menú de la bandeja y las notas de la versión siguen el idioma que elijas: español o inglés.',
  },
  {
    q: '¿Es gratis?',
    a: 'Sí. StreamRecorder es open source bajo GPL-3.0. Los instaladores para Windows, macOS y Linux están en GitHub Releases.',
  },
];

const PLATFORM_ROWS = [
  ['Chaturbate', 'Salas públicas, vídeo y sonido'],
  ['Stripchat', 'URL localizadas y selección de calidad'],
  ['AmateurTV', 'Salas SAMPLE-AES y EasyStream'],
  ['CamSoda', 'API de directos con informes claros de 403'],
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
            <p className={styles.eyebrow}>StreamRecorderApp · Grabación automática</p>
            <h1>Grabar Chaturbate, Stripchat, AmateurTV y CamSoda</h1>
            <p className={styles.lead}>
              StreamRecorder de StreamRecorderApp vigila los modelos de Chaturbate, Stripchat,
              AmateurTV y CamSoda a los que sigues y los graba cuando empiezan el directo.
              Obtienes archivos MP4 limpios, una biblioteca local, un visor de nueve cámaras y
              el espacio de trabajo Ledger. Sin cuenta, sin nube y sin telemetría en la
              aplicación.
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
                href={`${REPO}/releases/latest`}
              >
                Descargar la última versión
              </Link>
            </div>
            <p className={styles.heroNote}>
              Windows, macOS y Linux. Gratis y open source bajo GPL-3.0. Proyecto
              independiente, no afiliado a StreamRecorder.io.
            </p>
          </div>
          <div className={styles.seoPanel}>
            <div className={styles.figureBar}>
              <span>Salas compatibles</span>
              <span>4 plataformas</span>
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
              Solo salas públicas. Un MP4 por sesión, con el nombre del modelo, la plataforma y
              la fecha.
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
      'Añade los modelos que sigues',
      'Pega un enlace de sala o escribe un nombre de usuario, o pega un enlace en la búsqueda para encontrar ese modelo exacto en su plataforma.',
    ],
    [
      'Déjalo vigilando',
      'El motor comprueba según tu programación, graba por segmentos y sobrevive a bloqueos y reinicios. Los renderizados siguen funcionando cuando se detiene la vigilancia.',
    ],
    [
      'Abre la biblioteca',
      'Cada sesión se convierte en un MP4 con el nombre del modelo y la fecha, listo para reproducir, recortar, etiquetar o limpiar.',
    ],
  ];
  return (
    <section className={styles.section}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Tres pasos y ya está funcionando.</h2>
          <p>
            La aplicación de escritorio es un cliente local de un motor Python. La grabación,
            la unión y los metadatos de la biblioteca se quedan en tu máquina.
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
            <h2>Mira mientras graba.</h2>
            <p>
              La sección Visor está junto a la lista de grabaciones. Abre hasta nueve directos
              en una cuadrícula mientras el motor sigue escribiendo el MP4 real en segundo
              plano.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Conjuntos de cámaras guardados y mosaicos que se reordenan arrastrando.</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Las teclas 1–9 dirigen el audio; selector de calidad por mosaico.</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Las listas de reproducción de audio y vídeo separadas se mantienen sincronizadas.</span>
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
                    Hueco libre
                  </div>
                ),
              )}
            </div>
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

function RenderSection() {
  return (
    <section className={clsx(styles.section, styles.bandSurface)}>
      <div className={styles.container}>
        <div className={styles.splitHead}>
          <h2>Qué ocurre cuando termina un programa.</h2>
          <p>
            El modo de copia une los fragmentos tal como llegaron. La recodificación es
            opcional y usa el mejor codificador por hardware disponible, con alternativa por
            CPU.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Unir sin recodificar</h3>
            <p>
              Rápido, sin pérdida y funciona en cualquier equipo sin GPU. Conserva el códec y
              la calidad originales.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Predeterminado para la mayoría de grabaciones</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Corrige reinicios de marca de tiempo y huecos coherentes</span>
              </li>
            </ul>
          </article>
          <article>
            <h3>Recodificar con GPU o CPU</h3>
            <p>
              Archivos más pequeños en H.264, HEVC o AV1 con NVENC, AMF, Quick Sync, VA-API o
              VideoToolbox, con vuelta a codificadores de CPU cuando es necesario.
            </p>
            <ul className={styles.checkList}>
              <li>
                <Icon name="check" />
                <span>Marca de agua opcional y anulaciones por modelo</span>
              </li>
              <li>
                <Icon name="check" />
                <span>Decodificación por GPU cuando esté disponible</span>
              </li>
            </ul>
          </article>
        </div>
        <div className={styles.filenameStrip}>
          <span>Nombre del vídeo final</span>
          <code>{'{model_username}-{platform}-{DateTime}.mp4'}</code>
          <span className={styles.filenameNote}>
            Más detalles en la <Link to="/docs/rendering">guía de renderizado</Link>.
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
          <h2>Aplicación de escritorio o motor sin interfaz.</h2>
          <p>
            Usa la aplicación nativa para el espacio de trabajo Ledger, el icono de la
            bandeja y las actualizaciones automáticas, o ejecuta el mismo motor en un servidor
            y abre el panel en un navegador.
          </p>
        </div>
        <div className={styles.compareGrid}>
          <article>
            <h3>Aplicación de escritorio</h3>
            <p>
              Cliente Tauri + Svelte para Windows, macOS y Linux. Arranca el motor como
              proceso auxiliar, gestiona las notificaciones y las actualizaciones y guarda los
              modelos y ajustes en tu carpeta de datos de usuario.
            </p>
            <Link className={styles.textLink} to="/docs/install">
              Instalar la aplicación de escritorio
            </Link>
          </article>
          <article>
            <h3>Motor sin interfaz</h3>
            <p>
              El motor Python expone una API HTTP local y sirve el panel completo desde un
              único proceso. El repositorio incluye un Dockerfile y un docker-compose.yml para
              un servidor con soporte de aceleración por hardware.
            </p>
            <Link className={styles.textLink} to="/docs/server">
              Ejecutarlo en un servidor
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
            <h2>Privado por defecto.</h2>
            <p>
              Sin cuenta, sin servicio en la nube y sin telemetría en la aplicación. Los
              modelos, ajustes, registros y grabaciones permanecen en las carpetas que elijas
              en tu propia máquina. Esta web usa GoatCounter sin cookies.
            </p>
            <Link className={styles.darkLink} to="/docs/privacy">
              Leer privacidad y flujo de datos
            </Link>
            <br />
            <Link className={styles.darkLink} to="/docs/verify">
              Verificar descargas
            </Link>
          </div>
          <ul className={styles.localList}>
            <li>
              <strong>Tus archivos</strong>
              <span>
                Los vídeos siguen siendo archivos MP4 normales en tu carpeta de grabaciones;
                los metadatos de la biblioteca son pequeños archivos JSON que puedes respaldar.
              </span>
            </li>
            <li>
              <strong>Open source</strong>
              <span>
                Código GPL-3.0 e instaladores precompilados. El motor se ejecuta localmente en
                127.0.0.1.
              </span>
            </li>
            <li>
              <strong>Inglés y español</strong>
              <span>
                La interfaz, los registros, las notificaciones, el menú de la bandeja y las
                notas de actualización siguen el idioma elegido.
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
          <h2>Antes de instalar.</h2>
          <p>
            Las respuestas breves. La referencia completa cubre grabación, renderizado,
            ajustes y detalles de las plataformas.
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
          Lee la <Link to="/docs/responsible-use">guía de grabación responsable</Link>, la{' '}
          <Link to="/docs/compare/streamrecorder-vs-streamrecorder-io">
            comparativa factual con StreamRecorder.io
          </Link>{' '}
          y <Link to="/docs/privacy">privacidad y flujo de datos</Link>.
        </p>
      </div>
    </section>
  );
}

export default function RecordLiveStreams() {
  return (
    <Layout
      title="Grabar Chaturbate, Stripchat, AmateurTV y CamSoda"
      description="App gratuita y open source que graba directos públicos de Chaturbate, Stripchat, AmateurTV y CamSoda como MP4 en una biblioteca local."
    >
      <Head>
        <meta
          name="keywords"
          content="grabar Chaturbate, grabar Stripchat, grabar AmateurTV, grabar CamSoda, grabador de directos, record live streams, StreamRecorderApp, StreamRecorder, open source, self-hosted"
        />
        <meta
          property="og:image:alt"
          content="StreamRecorderApp - grabador de directos open source para Chaturbate, Stripchat, AmateurTV y CamSoda"
        />
        <meta
          name="twitter:image:alt"
          content="StreamRecorderApp - grabador de directos open source para Chaturbate, Stripchat, AmateurTV y CamSoda"
        />
        <script type="application/ld+json">
          {JSON.stringify(landingStructuredData('es', FAQ))}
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
            <LegalNotice locale="es" />
          </div>
        </section>
        <section className={styles.section}>
          <div className={styles.container}>
            <div className={styles.closeInner}>
              <div>
                <h2>Instálalo, añade un modelo y pulsa iniciar.</h2>
                <p>Windows, macOS y Linux. Sin cuenta, sin nube y sin telemetría en la app.</p>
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
                  href={REPO}
                >
                  Ver en GitHub
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>
    </Layout>
  );
}

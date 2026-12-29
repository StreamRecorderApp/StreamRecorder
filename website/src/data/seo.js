export const SITE_ORIGIN = 'https://streamrecorderapp.github.io';
export const SITE_BASE = `${SITE_ORIGIN}/StreamRecorder/`;
export const REPO = 'https://github.com/StreamRecorderApp/StreamRecorder';

export function organizationId() {
  return `${SITE_BASE}#organization`;
}

export function websiteId() {
  return `${SITE_BASE}#website`;
}

export function appId() {
  return `${SITE_BASE}#app`;
}

export function entityGraph(locale) {
  const es = locale === 'es';
  return [
    {
      '@type': 'Organization',
      '@id': organizationId(),
      name: 'StreamRecorderApp',
      alternateName: 'StreamRecorder',
      url: 'https://github.com/StreamRecorderApp',
      sameAs: [REPO, `${REPO}/releases`],
      logo: `${SITE_BASE}img/icon.png`,
    },
    {
      '@type': 'WebSite',
      '@id': websiteId(),
      url: SITE_BASE,
      name: 'StreamRecorderApp',
      alternateName: 'StreamRecorder',
      inLanguage: ['en', 'es'],
      publisher: { '@id': organizationId() },
    },
    {
      '@type': 'SoftwareApplication',
      '@id': appId(),
      name: 'StreamRecorder',
      alternateName: 'StreamRecorderApp',
      disambiguatingDescription: es
        ? 'Grabador de directos local y open source de StreamRecorderApp. No está afiliado al servicio en la nube StreamRecorder.io.'
        : 'Local, open-source desktop stream recorder by StreamRecorderApp. Not affiliated with the cloud service StreamRecorder.io.',
      url: SITE_BASE,
      downloadUrl: `${REPO}/releases/latest`,
      applicationCategory: 'MultimediaApplication',
      operatingSystem: 'Windows, macOS, Linux',
      license: 'https://www.gnu.org/licenses/gpl-3.0.html',
      isAccessibleForFree: true,
      offers: {
        '@type': 'Offer',
        price: '0',
        priceCurrency: 'USD',
      },
      author: { '@id': organizationId() },
      publisher: { '@id': organizationId() },
      sameAs: [REPO],
      screenshot: `${SITE_BASE}img/showreel-poster.jpg`,
      description: es
        ? 'Aplicación de escritorio gratuita y open source que graba directos públicos de Chaturbate, Stripchat, AmateurTV y CamSoda en una biblioteca local de MP4.'
        : 'Free, open-source desktop app that records public live streams from Chaturbate, Stripchat, AmateurTV and CamSoda into a local MP4 library.',
      featureList: es
        ? [
            'Grabación automática de directos públicos',
            'Captura por segmentos con recuperación ante bloqueos',
            'Remux sin pérdida o recodificación con GPU/CPU',
            'Visor en directo de nueve cámaras',
            'Biblioteca local con clips, etiquetas y listas de reproducción',
            'Interfaz en inglés y español',
          ]
        : [
            'Automatic recording of public live streams',
            'Segment-based capture with stall recovery',
            'Lossless remux or GPU/CPU re-encoding',
            'Nine-camera live viewer',
            'Local library with clips, tags and playlists',
            'English and Spanish interface',
          ],
      inLanguage: locale,
    },
  ];
}

export function homeStructuredData(locale = 'en') {
  return {
    '@context': 'https://schema.org',
    '@graph': entityGraph(locale),
  };
}

export function landingStructuredData(locale, faq, pageSlug = 'record-live-streams') {
  const base = `${SITE_BASE}${pageSlug}/`;
  const es = locale === 'es';
  return {
    '@context': 'https://schema.org',
    '@graph': [
      ...entityGraph(locale),
      {
        '@type': 'WebPage',
        '@id': `${base}#webpage`,
        url: base,
        name: es
          ? 'Grabar Chaturbate, Stripchat, AmateurTV y CamSoda'
          : 'Record Chaturbate, Stripchat, AmateurTV & CamSoda',
        inLanguage: locale,
        isPartOf: { '@id': websiteId() },
        about: { '@id': appId() },
      },
      {
        '@type': 'FAQPage',
        '@id': `${base}#faq`,
        inLanguage: locale,
        mainEntity: faq.map(({ q, a }) => ({
          '@type': 'Question',
          name: q,
          acceptedAnswer: { '@type': 'Answer', text: a },
        })),
      },
    ],
  };
}

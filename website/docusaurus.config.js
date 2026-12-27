const { themes } = require('prism-react-renderer');

const codeTheme = {
  ...themes.oneDark,
  styles: themes.oneDark.styles.map((entry) =>
    entry.types.includes('comment')
      ? { ...entry, style: { ...entry.style, color: '#a7b0bd' } }
      : entry,
  ),
};

const repo = 'https://github.com/StreamRecorderApp/StreamRecorder';

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'StreamRecorder',
  tagline: 'Every live stream, kept.',
  favicon: 'img/icon.png',

  scripts: [
    // GoatCounter (privacy-friendly analytics). Create the site at goatcounter.com
    // and change the code below if it is taken.
    {
      src: 'https://gc.zgo.at/count.js',
      defer: true,
      'data-goatcounter': 'https://streamrecorder.goatcounter.com/count',
    },
  ],

  url: 'https://streamrecorderapp.github.io',
  baseUrl: '/StreamRecorder/',
  organizationName: 'StreamRecorderApp',
  projectName: 'StreamRecorder',
  trailingSlash: false,

  onBrokenLinks: 'throw',

  markdown: {
    hooks: {
      onBrokenMarkdownLinks: 'warn',
    },
  },

  i18n: {
    defaultLocale: 'en',
    locales: ['en', 'es'],
    localeConfigs: {
      en: { label: 'English', direction: 'ltr', htmlLang: 'en' },
      es: { label: 'Español', direction: 'ltr', htmlLang: 'es' },
    },
  },

  presets: [
    [
      'classic',
      /** @type {import('@docusaurus/preset-classic').Options} */
      ({
        docs: {
          sidebarPath: require.resolve('./sidebars.js'),
          editUrl: `${repo}/edit/main/website/`,
          breadcrumbs: true,
          showLastUpdateAuthor: false,
          showLastUpdateTime: false,
        },
        blog: {
          blogTitle: 'News',
          blogDescription: 'Release notes and progress on StreamRecorder.',
          postsPerPage: 10,
          showReadingTime: true,
          blogSidebarTitle: 'All posts',
          blogSidebarCount: 'ALL',
        },
        theme: {
          customCss: require.resolve('./src/css/custom.css'),
        },
      }),
    ],
  ],

  clientModules: [require.resolve('./src/clientModules/analytics.js')],

  plugins: [
    [
      require.resolve('@easyops-cn/docusaurus-search-local'),
      {
        hashed: true,
        language: ['en', 'es'],
        highlightSearchTermsOnTargetPage: true,
        explicitSearchResultPath: true,
        docsRouteBasePath: '/docs',
        searchResultLimits: 8,
        searchResultContextMaxLength: 56,
      },
    ],
  ],

  themeConfig:
    /** @type {import('@docusaurus/preset-classic').ThemeConfig} */
    ({
      image: 'img/showreel-poster.jpg',
      metadata: [
        {
          name: 'theme-color',
          content: '#0e1014',
        },
        {
          name: 'description',
          content:
            'Documentation for StreamRecorder: an open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda, with the Ledger workspace, a nine-camera live viewer, a local library and GPU rendering.',
        },
        {
          name: 'keywords',
          content:
            'StreamRecorder, live stream recorder, automatic stream recorder, record live streams, Chaturbate recorder, Stripchat recorder, AmateurTV recorder, CamSoda recorder, open source, self-hosted, local, Windows, macOS, Linux, NVENC, AMF, Quick Sync, VA-API, VideoToolbox, Tauri, Ledger, live viewer, English, Spanish',
        },
        {
          property: 'og:type',
          content: 'website',
        },
        {
          property: 'og:site_name',
          content: 'StreamRecorder',
        },
        {
          property: 'og:image:alt',
          content:
            'StreamRecorder — open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda',
        },
        {
          property: 'og:image:width',
          content: '1920',
        },
        {
          property: 'og:image:height',
          content: '1080',
        },
        {
          name: 'twitter:image:alt',
          content:
            'StreamRecorder — open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda',
        },
      ],
      colorMode: {
        defaultMode: 'dark',
        disableSwitch: true,
        respectPrefersColorScheme: false,
      },
      navbar: {
        title: 'StreamRecorder',
        logo: {
          alt: '',
          src: 'img/icon.png',
        },
        items: [
          { to: '/docs/', label: 'Docs', position: 'left' },
          { to: '/docs/install', label: 'Install', position: 'left' },
          { to: '/docs/troubleshooting', label: 'Troubleshooting', position: 'left' },
          { to: '/blog', label: 'News', position: 'left' },
          { href: repo, label: 'GitHub', position: 'right' },
          { href: `${repo}/releases`, label: 'Releases', position: 'right' },
          { type: 'localeDropdown', position: 'right' },
        ],
      },
      footer: {
        style: 'dark',
        links: [
          {
            title: 'Documentation',
            items: [
              { label: 'Getting started', to: '/docs/' },
              { label: 'Install', to: '/docs/install' },
              { label: 'Record live streams', to: '/record-live-streams' },
              { label: 'Configuration', to: '/docs/configuration' },
              { label: 'Troubleshooting', to: '/docs/troubleshooting' },
              { label: 'News', to: '/blog' },
            ],
          },
          {
            title: 'Project',
            items: [
              { label: 'GitHub', href: repo },
              { label: 'Releases', href: `${repo}/releases` },
              { label: 'Changelog', href: `${repo}/blob/main/CHANGELOG.md` },
              { label: 'License (GPL-3.0)', href: `${repo}/blob/main/LICENSE` },
            ],
          },
          {
            title: 'Development',
            items: [
              { label: 'Build from source', to: '/docs/build' },
              { label: 'Architecture', to: '/docs/architecture' },
              { label: 'Contributing', to: '/docs/contributing' },
              { label: 'Issues', href: `${repo}/issues` },
            ],
          },
        ],
        copyright: `Copyright © ${new Date().getFullYear()} StreamRecorder. Built with Docusaurus.`,
      },
      prism: {
        theme: codeTheme,
        darkTheme: codeTheme,
        additionalLanguages: ['bash', 'json', 'yaml', 'powershell', 'python', 'rust'],
      },
      tableOfContents: {
        minHeadingLevel: 2,
        maxHeadingLevel: 4,
      },
    }),
};

module.exports = config;

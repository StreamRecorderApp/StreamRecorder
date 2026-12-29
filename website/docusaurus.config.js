const path = require('path');
const { execSync } = require('child_process');
const fs = require('fs-extra');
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
const siteBase = 'https://streamrecorderapp.github.io/StreamRecorder/';

const SITEMAP_EXCLUDE =
  /\/(search|blog\/archive|blog\/authors|blog\/tags)(\/|$)/;

function gitDateFor(pathspec) {
  try {
    return (
      execSync(`git log -1 --format=%cs -- ${pathspec}`, {
        cwd: path.resolve(__dirname, '..'),
        stdio: ['ignore', 'pipe', 'ignore'],
      })
        .toString()
        .trim() || null
    );
  } catch {
    return null;
  }
}

function cleanLocalizedStatic() {
  return {
    name: 'clean-localized-static',
    async postBuild({ outDir }) {
      const resolved = path.resolve(outDir);
      if (path.basename(resolved) === 'es') {
        await fs.remove(path.join(resolved, 'es'));
      }
    },
  };
}

function localizedSitemapItem(item) {
  const match = item.url.match(
    /^(https:\/\/streamrecorderapp\.github\.io\/StreamRecorder\/)(es\/)?(.*)$/,
  );
  if (!match) return item;
  const [, base, esPrefix, rest] = match;
  const enUrl = `${base}${rest}`;
  const esUrl = `${base}es/${rest}`;
  return {
    ...item,
    links: [
      { lang: 'en', url: enUrl },
      { lang: 'es', url: esUrl },
      { lang: 'x-default', url: enUrl },
    ],
  };
}

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'StreamRecorderApp',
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
  trailingSlash: true,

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
          showLastUpdateTime: true,
        },
        sitemap: {
          lastmod: 'date',
          changefreq: null,
          priority: null,
          async createSitemapItems({ routes, siteConfig, defaultCreateSitemapItems }) {
            const items = await defaultCreateSitemapItems({ routes, siteConfig });
            const blogDate = gitDateFor('website/blog');
            return items
              .filter((item) => !SITEMAP_EXCLUDE.test(item.url))
              .map((item) =>
                localizedSitemapItem({
                  ...item,
                  lastmod:
                    item.lastmod ||
                    (/\/blog\/$/.test(item.url) ? blogDate : undefined),
                }),
              );
          },
        },
        blog: {
          blogTitle: 'News',
          blogDescription: 'Release notes and progress on StreamRecorderApp.',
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
    cleanLocalizedStatic,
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
            'StreamRecorderApp is a local, open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda.',
        },
        {
          name: 'keywords',
          content:
            'StreamRecorderApp, StreamRecorder live stream recorder, automatic stream recorder, record live streams, Chaturbate recorder, Stripchat recorder, AmateurTV recorder, CamSoda recorder, open source, self-hosted, local, Windows, macOS, Linux, NVENC, AMF, Quick Sync, VA-API, VideoToolbox, Tauri, Ledger, live viewer, English, Spanish',
        },
        {
          property: 'og:type',
          content: 'website',
        },
        {
          property: 'og:site_name',
          content: 'StreamRecorderApp',
        },
        {
          property: 'og:image:width',
          content: '1920',
        },
        {
          property: 'og:image:height',
          content: '1080',
        },
      ],
      colorMode: {
        defaultMode: 'dark',
        disableSwitch: false,
        respectPrefersColorScheme: true,
      },
      navbar: {
        title: 'StreamRecorderApp',
        logo: {
          alt: '',
          src: 'img/icon.png',
        },
        items: [
          { to: '/docs/', label: 'Docs', position: 'left' },
          { to: '/docs/install', label: 'Install', position: 'left' },
          { to: '/docs/responsible-use', label: 'Responsible use', position: 'left' },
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
              { label: 'Responsible use', to: '/docs/responsible-use' },
              { label: 'Configuration', to: '/docs/configuration' },
              { label: 'Troubleshooting', to: '/docs/troubleshooting' },
              { label: 'News', to: '/blog' },
            ],
          },
          {
            title: 'Trust and legal',
            items: [
              { label: 'About and contact', to: '/docs/about' },
              { label: 'Privacy', to: '/docs/privacy' },
              { label: 'Verify downloads', to: '/docs/verify' },
              { label: 'Compare with StreamRecorder.io', to: '/docs/compare/streamrecorder-vs-streamrecorder-io' },
              { label: 'Open source and self-hosted', to: '/docs/self-hosted' },
              { label: 'Platform status', to: '/docs/platform-status' },
            ],
          },
          {
            title: 'Project',
            items: [
              { label: 'GitHub', href: repo },
              { label: 'Releases', href: `${repo}/releases` },
              { label: 'Changelog', href: `${repo}/blob/main/CHANGELOG.md` },
              { label: 'License (GPL-3.0)', href: `${repo}/blob/main/LICENSE` },
              { label: 'Security policy', href: `${repo}/blob/main/SECURITY.md` },
              { label: 'Issues', href: `${repo}/issues` },
            ],
          },
          {
            title: 'Development',
            items: [
              { label: 'Build from source', to: '/docs/build' },
              { label: 'Architecture', to: '/docs/architecture' },
              { label: 'Contributing', to: '/docs/contributing' },
            ],
          },
        ],
        copyright: `Copyright © ${new Date().getFullYear()} StreamRecorderApp. Not affiliated with StreamRecorder.io. Built with Docusaurus.`,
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

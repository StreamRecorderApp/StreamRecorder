/** @type {import('@docusaurus/plugin-content-docs').SidebarsConfig} */
const sidebars = {
  docs: [
    {
      type: 'category',
      label: 'Getting started',
      collapsed: false,
      items: ['intro', 'responsible-use', 'install', 'quickstart', 'server'],
    },
    {
      type: 'category',
      label: 'Using StreamRecorder',
      collapsed: false,
      items: [
        'workspace',
        'models',
        'recording',
        'rendering',
        'live-viewer',
        'library',
        'settings',
        'updates',
      ],
    },
    {
      type: 'category',
      label: 'Platform guides',
      collapsed: false,
      items: [
        'platforms/chaturbate',
        'platforms/stripchat',
        'platforms/amateurtv',
        'platforms/camsoda',
        'platform-status',
      ],
    },
    {
      type: 'category',
      label: 'Guides',
      collapsed: false,
      items: [
        'guides/install-streamrecorder',
        'guides/record-from-the-first-segment',
        'guides/live-viewer',
        'guides/http-403-410',
        'guides/continuity-gaps',
        'guides/audio-video-desync',
      ],
    },
    {
      type: 'category',
      label: 'Compare and alternatives',
      collapsed: false,
      items: [
        'compare/streamrecorder-vs-streamrecorder-io',
        'compare/streamrecorder-vs-capturegem',
        'compare/streamrecorder-vs-vodlabs',
        'compare/streamrecorder-vs-streamlink-yt-dlp-obs',
      ],
    },
    {
      type: 'category',
      label: 'Trust and project',
      collapsed: false,
      items: ['about', 'privacy', 'verify', 'self-hosted'],
    },
    {
      type: 'category',
      label: 'Reference',
      collapsed: false,
      items: ['configuration', 'cli', 'troubleshooting'],
    },
    {
      type: 'category',
      label: 'Development',
      collapsed: true,
      items: ['build', 'architecture', 'contributing'],
    },
  ],
};

module.exports = sidebars;

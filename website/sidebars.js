/** @type {import('@docusaurus/plugin-content-docs').SidebarsConfig} */
const sidebars = {
  docs: [
    {
      type: 'category',
      label: 'Getting started',
      collapsed: false,
      items: ['intro', 'install', 'quickstart', 'server'],
    },
    {
      type: 'category',
      label: 'Using StreamRecorder',
      collapsed: false,
      items: ['workspace', 'models', 'recording', 'rendering', 'live-viewer', 'library', 'settings', 'updates'],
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

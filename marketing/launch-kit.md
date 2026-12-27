# Listing and verification texts

Ready-to-paste copy for directories and search engines. Nothing here is published
automatically; each form needs your account. For UTM links, GoatCounter events and the monthly
metrics routine, see [tracking.md](tracking.md).

## AlternativeTo

- **Name**: StreamRecorder
- **Tagline**: Every live stream, kept.
- **Website**: https://streamrecorderapp.github.io/StreamRecorder/
- **License**: Open source, GPL-3.0
- **Platforms**: Windows, macOS (Apple Silicon), Linux
- **Categories**: Video, Streaming, Download Manager
- **Alternative to**: OBS Studio (for recording), yt-dlp (for live streams), Streamlink

Short description (max ~200 characters):

> Desktop app that records live streams from Chaturbate, Stripchat, AmateurTV and CamSoda while
> you watch them, with a built-in multi-camera viewer, HLS remuxing and NVENC encoding.

Long description:

> StreamRecorder watches a list of models and starts recording when they go live. The engine
> runs locally, keeps a library of the recordings, remuxes HLS to MP4 without re-encoding and
> can encode with NVENC when an NVIDIA card is available. A live viewer plays up to four
> streams in a grid, with audio, and you can drag the tiles to choose the order. There are no
> accounts, no cloud and no telemetry: models, settings and videos stay on your computer.
> Windows builds include ffmpeg; macOS and Linux use the system one. The app is written in
> Python (engine) and Tauri + Svelte (desktop), and is licensed under the GPL-3.0.

Suggested tags: `stream recorder`, `live recording`, `chaturbate`, `stripchat`, `amateurtv`,
`camsoda`, `tauri`, `self-hosted`, `privacy`, `nvenc`.

## Google Search Console

1. Open <https://search.google.com/search-console> and add a **URL prefix** property:
   `https://streamrecorderapp.github.io/StreamRecorder/`
2. Choose **HTML tag** verification. It gives you a meta tag like:
   ```html
   <meta name="google-site-verification" content="XXXXXXXX" />
   ```
3. Add it to the `metadata` array in `website/docusaurus.config.js` next to the existing
   description and keywords entries, commit and push. The Docs workflow redeploys the site.
4. Back in Search Console press **Verify**.
5. Submit the sitemap: `https://streamrecorderapp.github.io/StreamRecorder/sitemap.xml`.

Alternatively choose **HTML file** and drop `googleXXXXXXXX.html` into `website/static/`; the
file is served as-is after the next deploy.

### Bing Webmaster Tools

Import the site directly from Search Console at <https://www.bing.com/webmasters> once Google
verification works. Same sitemap URL.

## After verification

- Request indexing for the landing page, `/docs/install` and the newest blog post, so they do
  not wait for the crawler.
- Check **Pages → Not indexed** after a week. The usual culprit is the same title on several
  platform guides; the descriptions are already distinct, so start there.

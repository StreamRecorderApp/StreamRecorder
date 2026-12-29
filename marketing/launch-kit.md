# Listing and verification texts

Ready-to-paste copy for directories and search engines. Nothing here is published
automatically; each form needs your account. For UTM links, GoatCounter events and the monthly
metrics routine, see [tracking.md](tracking.md).

## Canonical identity (use in every listing)

- **Entity / project name**: StreamRecorderApp
- **Product name**: StreamRecorder
- **Not affiliated with**: StreamRecorder.io (a separate cloud recording service)
- **Website**: https://streamrecorderapp.github.io/StreamRecorder/
- **Repository**: https://github.com/StreamRecorderApp/StreamRecorder
- **Pricing**: free, $0, no account, no subscription
- **License**: GPL-3.0 (open source)
- **Platforms**: Windows, macOS (Apple Silicon), Linux, optional Docker/headless engine
- **Supported sites**: Chaturbate, Stripchat, AmateurTV, CamSoda — public rooms only

## AlternativeTo (and similar directories)

Check each directory's rules on adult-related software before submitting.

- **Name**: StreamRecorderApp (StreamRecorder)
- **Tagline**: Local, open-source live stream recorder for Chaturbate, Stripchat, AmateurTV and CamSoda.
- **Website**: https://streamrecorderapp.github.io/StreamRecorder/
- **License**: Open source, GPL-3.0
- **Price**: Free ($0)
- **Platforms**: Windows, macOS (Apple Silicon), Linux; Docker/headless engine
- **Categories**: Video, Streaming, Download Manager
- **Alternative to**: OBS Studio (for recording), yt-dlp (for live streams), Streamlink,
  StreamRecorder.io (different product; not affiliated)

Short description (max ~200 characters):

> Local, open-source desktop app that records public Chaturbate, Stripchat, AmateurTV and
> CamSoda streams to MP4, with a nine-camera viewer and GPU/CPU rendering.

Long description:

> StreamRecorderApp makes StreamRecorder, a free and open-source desktop app that watches a list
> of models and starts recording when they go live. Supported public rooms are Chaturbate,
> Stripchat, AmateurTV and CamSoda. The engine runs locally, keeps a library of the recordings,
> remuxes HLS to MP4 without re-encoding and can optionally re-encode with NVIDIA NVENC, AMD AMF,
> Intel Quick Sync, VA-API or VideoToolbox, falling back to CPU. The live viewer plays up to nine
> streams in a grid with audio, saved camera sets and drag-to-reorder tiles. There are no
> accounts, no cloud archive and no telemetry in the app; models, settings and videos stay on
> your computer. The documentation website uses cookieless GoatCounter analytics. Windows builds
> include ffmpeg; macOS and Linux use the system ffmpeg. Standard HLS capture downloads segments in
> worker threads with a browser-like HTTP session; ffmpeg handles AmateurTV HLS capture, remuxing
> and re-encoding. The app is written in Python (engine) and Tauri + Svelte (desktop), is
> licensed under GPL-3.0 and has an English and Spanish interface. It is not affiliated with
> StreamRecorder.io.
>
> **Responsible use (18+):** Public is not permission to record. Automated recording may violate
> platform terms and creators' rights. Use the app only for content you are allowed to record,
> respect the official platform terms and the law where you live:
> Chaturbate https://chaturbate.com/terms/ ·
> Stripchat https://stripchat.com/terms ·
> CamSoda https://www.camsoda.com/help/safety-security ·
> Amateur.tv https://es.amateur.tv/web/conditions

Suggested tags: `stream recorder`, `live recording`, `chaturbate`, `stripchat`, `amateurtv`,
`camsoda`, `open source`, `self-hosted`, `privacy`, `gpu encoding`.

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
5. Submit the sitemap index: `https://streamrecorderapp.github.io/StreamRecorder/sitemap-index.xml`.

Alternatively choose **HTML file** and drop `googleXXXXXXXX.html` into `website/static/`; the
file is served as-is after the next deploy.

### Bing Webmaster Tools

Import the site directly from Search Console at <https://www.bing.com/webmasters> once Google
verification works. Same sitemap index URL.

## After verification

- Request indexing for the home page, `/docs/install/`, `/docs/responsible-use/`,
  `/docs/compare/streamrecorder-vs-streamrecorder-io/` and the newest blog post, so they do not
  wait for the crawler.
- Check **Pages → Not indexed** after a week. Internal search and thin blog archive/tag/author
  pages are intentionally `noindex`; if another page is excluded, inspect its canonical and
  description in the built HTML.
- Keep directory copy unchanged except for verified facts; update the review date when platform
  coverage or pricing changes.

## Directory submission checklist

- [ ] Copy includes `StreamRecorderApp`, product `StreamRecorder` and "not affiliated with
      StreamRecorder.io".
- [ ] Copy includes the 18+ legal notice and platform terms links.
- [ ] Features match the current README: nine-camera viewer, four platforms including CamSoda,
      multi-vendor GPU/CPU encoding, Docker/headless option.
- [ ] Link points to the trailing-slash canonical URL (`https://streamrecorderapp.github.io/StreamRecorder/`).
- [ ] Directory rules on adult-adjacent content reviewed before submitting.

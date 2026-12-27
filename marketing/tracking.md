# Growth tracking: GoatCounter, UTM links and monthly metrics

How to measure where visitors come from and whether they download StreamRecorder.

## What is tracked

- **Page views** are collected by GoatCounter (`streamrecorder.goatcounter.com`), configured in
  `website/docusaurus.config.js`. It is cookieless and privacy-friendly.
- **Download button clicks** are recorded as GoatCounter events by
  `website/src/clientModules/analytics.js` for any link to `github.com/.../releases/latest`
  or a direct release asset:
  - `download/latest/<source>`: release button clicked;
  - `download/windows/<source>`, `download/macos/<source>`, `download/linux/<source>` if a
    direct asset link is added later;
  - `<source>` is the `utm_source` saved for the session, or `direct` when the link had no UTM.
- **Tagged visits** are recorded once per session when a visitor arrives with `utm_source`:
  - `campaign/visit/<source>`.

Conversion for a source is `download/latest/<source>` divided by `campaign/visit/<source>`.
GoatCounter's initial pageview also records the landing page; use the events above to compare
channels because they carry the source in the path.

## UTM conventions

Only tag links shared outside the site; never add UTM parameters to internal links or the
canonical URLs in the repository.

| Parameter | Values |
| --- | --- |
| `utm_source` | Channel: `reddit`, `x`, `hackernews`, `alternativeto`, `github`, `discord`, `youtube`, `forum`, `telegram`, ... |
| `utm_medium` | Type: `community`, `social`, `directory`, `video`, `newsletter`, `docs` |
| `utm_campaign` | Batch or release: `launch`, `guides-2026-12`, `release-0-14-6`, ... |

Keep `utm_source` lowercase with letters, digits and hyphens; it becomes part of the event path.

### Tagged link builder

Use the English or Spanish landing page as the destination (or a specific guide when that is the
content being shared):

```text
https://streamrecorderapp.github.io/StreamRecorder/?utm_source=<SOURCE>&utm_medium=<MEDIUM>&utm_campaign=<CAMPAIGN>
https://streamrecorderapp.github.io/StreamRecorder/es/?utm_source=<SOURCE>&utm_medium=<MEDIUM>&utm_campaign=<CAMPAIGN>
```

Examples:

```text
https://streamrecorderapp.github.io/StreamRecorder/?utm_source=reddit&utm_medium=community&utm_campaign=launch
https://streamrecorderapp.github.io/StreamRecorder/es/?utm_source=reddit&utm_medium=community&utm_campaign=launch
https://streamrecorderapp.github.io/StreamRecorder/docs/guides/install-streamrecorder?utm_source=alternativeto&utm_medium=directory&utm_campaign=launch
https://streamrecorderapp.github.io/StreamRecorder/docs/guides/record-from-first-segment?utm_source=x&utm_medium=social&utm_campaign=guides-2026-12
```

GitHub links in README or issues cannot report to GoatCounter; that traffic is visible in
GitHub's own traffic page and via release asset download counts.

## Monthly routine

1. Run the GitHub report (no token needed, but `GITHUB_TOKEN` avoids the strict rate limit):

   ```bash
   python scripts/growth_report.py
   python scripts/growth_report.py --days 30 --json > growth-2026-12.json
   ```

   It prints stars, forks, open issues, issues opened/closed in the last 30 days, and release
   asset downloads grouped by Windows/macOS/Linux. It counts release asset downloads, not clone
   traffic (clones include bots and automation).
2. Open <https://streamrecorder.goatcounter.com/> and note:
   - unique visitors and top referrers/sources;
   - totals for `campaign/visit/<source>` and `download/latest/<source>`;
   - conversion per source = downloads / tagged visits.
3. Add a row to [metrics.md](metrics.md) with the month's numbers and any notable issue or
   release. Keep the link or JSON snapshot next to it if needed.
4. Check Google Search Console (impressions, indexed pages, sitemaps) and the open issues list
   for the next content or fix priority.

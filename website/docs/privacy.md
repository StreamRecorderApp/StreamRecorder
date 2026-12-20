---
title: Privacy
sidebar_position: 11
description: What StreamRecorder and this website do (and do not) collect.
---

# Privacy

## The app

StreamRecorder runs entirely on your machine:

- No account, no cloud service and no telemetry. The app does not send usage data anywhere.
- Models, settings, recordings, logs and the public profile cache stay in your local data folder.
  The profile cache includes the public profile fields (real name and birth date too when the
  platform publishes them) and the public photos/video thumbnails found online.
- Network connections go only to the streaming platforms you add (to check if a model is live and
  fetch the stream), the hosts of public profile photos you view, and, optionally, a webhook URL
  or proxy that you configure yourself.
- When you open a model page, if **Search photos, videos and public profiles online**
  (`profile_online_search`, on by default) is active, the app searches Bing Images and Bing Videos
  with the model's username and platform, and checks the other supported platforms for a public
  profile with the same username. That request goes to `bing.com` (plus the result page you later
  open, if any); those services receive your IP address and the search query like any normal
  request. Public photos and video thumbnails from the results are cached locally in
  `profiles/media/`. The search only sends the username, platform and (if different) display name;
  it never sends the real name or birth date from the profile. You can turn the search off in
  **Settings → Network and alerts**.
- Update checks download `latest.json` and a signature from GitHub Releases; they send no personal
  data beyond a normal HTTPS request.

Recordings can contain personal data of third parties. You are responsible for how you store,
share or publish them, and for following the rules of the platform you record from and the law
where you live.

## This website

The documentation site is hosted on GitHub Pages. It uses [GoatCounter](https://www.goatcounter.com/),
a privacy-friendly analytics service:

- no cookies and no fingerprinting;
- aggregated page views and referrers, without storing IP addresses;
- the data is not sold or shared.

GitHub may keep technical logs (such as IP addresses) as described in
[GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).

## Contact

Questions or requests about data: open an issue at
[github.com/StreamRecorderApp/StreamRecorder](https://github.com/StreamRecorderApp/StreamRecorder/issues).

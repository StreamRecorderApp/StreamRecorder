# AUR package

`streamrecorder-bin` installs the prebuilt Linux build from GitHub Releases. It unpacks the
`.deb` (the same binaries the `.deb` ships) so the app and the engine land in `/usr/bin`.

The plain AUR name `streamrecorder` belongs to an unrelated project, so this package is
`streamrecorder-bin` and does not provide or conflict with that name.

## Publish it

You need an [AUR account](https://aur.archlinux.org/account/) with an SSH key uploaded to your
profile. From a Linux machine (or WSL):

```bash
git clone ssh://aur@aur.archlinux.org/streamrecorder-bin.git
cp packaging/aur/streamrecorder-bin/PKGBUILD packaging/aur/streamrecorder-bin/.SRCINFO \
   packaging/aur/streamrecorder-bin/streamrecorder-bin.install streamrecorder-bin/
cd streamrecorder-bin
makepkg --printsrcinfo > .SRCINFO   # keeps .SRCINFO in sync with PKGBUILD
git add PKGBUILD .SRCINFO streamrecorder-bin.install
git commit -m "0.10.12"
git push
```

## Update it for a new release

1. Change `pkgver` in `PKGBUILD`.
2. Put the SHA-256 of `StreamRecorder_<version>_amd64.deb` in `sha256sums_x86_64`
   (`sha256sum StreamRecorder_<version>_amd64.deb`, or read the `digest` field from the GitHub
   release asset).
3. Regenerate `.SRCINFO` with `makepkg --printsrcinfo > .SRCINFO`.
4. Commit and push.

The release scripts keep the checksums in `.SRCINFO` and `PKGBUILD` in step with GitHub; update
both files together.

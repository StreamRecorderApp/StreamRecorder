# AUR package

`streamrecorder-bin` installs the prebuilt Linux build from GitHub Releases. It unpacks the
`.deb` (the same binaries the `.deb` ships) so the app and the engine land in `/usr/bin`.

The plain AUR name `streamrecorder` belongs to an unrelated project, so this package is
`streamrecorder-bin` and does not provide or conflict with that name.

> AUR account registration is temporarily closed (HTTP 503), so the package is not published
> yet. Until it is, the `Paquete Arch` workflow builds the same PKGBUILD and attaches the
> resulting `.pkg.tar.zst` to every published release, and users install it with
> `sudo pacman -U streamrecorder-bin-<version>-1-x86_64.pkg.tar.zst`.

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

After the build finishes and the release has its final assets, run from the repository root:

```powershell
powershell -NoProfile -File packaging/aur/bump.ps1 -Version 0.10.13
```

The script reads the `.deb` SHA-256 from the GitHub release, rewrites `pkgver` and both
checksums in `PKGBUILD` and `.SRCINFO`, and prints the change. Use `-DryRun` to preview. Commit
both files with the release.

Then push to the AUR repository:

1. Regenerate `.SRCINFO` if you edited the PKGBUILD by hand:
   `makepkg --printsrcinfo > .SRCINFO`.
2. Commit and push to `ssh://aur@aur.archlinux.org/streamrecorder-bin.git`.

The digest changes when a build is re-run, because every run produces fresh binaries. Always
take the checksum from the release you are going to publish, never from an older run.


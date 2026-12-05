# Installing xerm

This file is included in the release tarball. There are two ways in: unpack a release, or build from
source. Either way the install is user-level (`~/.local`), the daemon is a systemd user service, and
closing the window never stops it.

## Two ways to install

### A0. Debian, Ubuntu, Mint (.deb)

```bash
sudo apt install ./xerm_<version>_amd64.deb   # pulls in every system package it needs
systemctl --user enable --now xerm.service && xerm doctor
```

Build it yourself with `scripts/package-deb.sh`. Other platforms: see "Platforms" in the README.

### A. Release tarball

```
tar xzf xerm-v<version>-linux-amd64.tar.gz
cd xerm-v<version>-linux-amd64
cat README.md                 # what xerm is and what it can do
./install.sh --help
./install.sh --apt            # add --apt to install missing system packages with sudo
xerm doctor
```

The tarball contains `bin/xerm`, `bin/xerm-ui`, the Python window in `lib/xerm_ui/`, the desktop
entries, the Cinnamon applets, the `/xerm-demo` skill, `install.sh`, `uninstall.sh`, `README.md`,
`INSTALL.md`, `VERSION` and `docs/`. It does not contain your data, logins or agent transcripts.

### B. From source

```
scripts/package.sh                         # builds dist/xerm-<version>-linux-<arch>.tar.gz
tar xzf dist/xerm-*.tar.gz && cd xerm-*/
./install.sh
```

## Requirements

- Linux with systemd (user services), `tmux`, `notify-send` (libnotify-bin).
- For the window: `python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-vte-2.91`.
- Optional: `xprintidle` (hands-on time in Hours), `subl` (open in Sublime Text).

The installer prints the exact `sudo apt install ...` line for anything missing, or runs it with `--apt`.

## Install

`./install.sh` installs to `~/.local`, enables the user service and lingering. `--prefix DIR` installs
elsewhere, `--no-service` skips the service, `--apt` installs missing system packages with sudo.
Lingering keeps the daemon running after you log out; the window is separate and closing it never
stops the daemon.

## Make every `claude` linkable

```
xerm shell-init install        # adds a small block to ~/.bashrc and ~/.zshrc (a backup is kept)
claude mcp add --scope user xerm -- xerm mcp   # optional: file-graph and task tools for agents
xerm tap install               # usage limits in the status line (per account when you add accounts)
```

`xerm shell-init uninstall` removes the block. If `xerm` is ever missing, `claude` still runs normally.

## WakaTime (optional)

`xerm waka set-key` (your API key, for your own time). Private leaderboards need a token from an app you
create at wakatime.com/apps with redirect URL `http://127.0.0.1:52341/callback`:
`xerm waka login --client-id ID` (the secret from `$XERM_WAKA_SECRET` or the first stdin line).

## Settings

`~/.config/xerm/env` is read by the service. `XERM_NOTIFY=0|1` desktop notifications, `XERM_AUTOSTART_HOURS=22-6`
lets queued tasks start on their own inside those hours (default: ask), `XERM_BULK_APPROVE=1` enables
"approve all" at start (it can also be switched in the window).

## Desktop polish (optional, separate bundle)

The macOS-like Cinnamon setup (WhiteSur theme, Inter, slim top bar, Plank dock, time-aware
wallpapers, Alt+Tab, shortcuts, laptop EQ, login screen) is exported separately as
`xerm-desktop-<version>.tar.gz` so people who only want xerm do not have to take it:

```
tar xzf xerm-desktop-*.tar.gz
cd xerm-desktop-*/
./install.sh --dry-run
./install.sh
./install.sh --with-panels      # xerm status + RAM + world clock in the top bar
```

`xerm-desktop/README.md` explains every option, and `xerm-desktop/INSTALL.md` is the step-by-step
version with a verification checklist, troubleshooting and rollback. It needs Cinnamon 6+ and no
root except for the opt-in `--with-system` and `--with-login` steps.

## Uninstall

`./uninstall.sh` removes the shell block, the usage tap, the service and the binaries. `--purge` also
deletes xerm's own data. Agent transcripts are never touched.

## Optional pieces

- **Phone**: install KDE Connect on laptop and phone, pair them, then `xerm phone on`. For the phone page away from home install
  Tailscale on both, then `xerm phone web on`, `xerm phone pair`, and (for https and notifications) `xerm phone https on`.
- **Capture**: `ffmpeg` and `gnome-screenshot` (screen recording and screenshots); `pactl` for voice and computer sound.
- **Documents**: `texlive` (`pdflatex`) compiles LaTeX; LibreOffice shows Word, Excel and slide files as pages.

- **Chromium browser**: the installer copies `electron/` and runs `electron/get-electron.py`, which downloads the Electron release (about 100 MB, needs the network, no Node), checks it against the release's SHASUMS256.txt and unpacks it. Without it xerm uses its built-in WebKit browser. To work on the browser, use Node 22.12 or newer and run `cd electron && npm ci && npm test`.
- **Browser links**: the installer adds `xerm-browser.desktop`. To make xerm the default browser:
  `xdg-settings set default-web-browser xerm-browser.desktop`.
- **VPN**: `sudo apt install tor` then `sudo systemctl disable --now tor` (xerm runs its own Tor), and
  `scripts/get-wireproxy.sh` (needs Go once) for WireGuard and NordVPN locations.
- **Calls**: Google Chrome, for Meet, Zoom and Teams links.
- **Clipboard from tmux**: `xclip`.

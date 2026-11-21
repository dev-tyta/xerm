# Installing xerm

## Requirements

- Linux with systemd (user services), `tmux`, `notify-send` (libnotify-bin).
- For the window: `python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91`.
- Optional: `xprintidle` (hands-on time in Hours), `subl` (open in Sublime Text).

The installer prints the exact `sudo apt install ...` line for anything missing, or runs it with `--apt`.

## Install

```
scripts/package.sh                         # builds dist/xerm-<version>-linux-<arch>.tar.gz
tar xzf dist/xerm-*.tar.gz && cd xerm-*/
./install.sh                               # installs to ~/.local, enables the user service and lingering
xerm doctor
```

`--prefix DIR` installs elsewhere, `--no-service` skips the service. Lingering keeps the daemon running after
you log out; the window is separate and closing it never stops the daemon.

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

## Uninstall

`./uninstall.sh` removes the shell block, the usage tap, the service and the binaries. `--purge` also
deletes xerm's own data. Agent transcripts are never touched.

## Optional pieces

- **Phone**: install KDE Connect on laptop and phone, pair them, then `xerm phone on`. For the phone page away from home install
  Tailscale on both, then `xerm phone web on`, `xerm phone pair`, and (for https and notifications) `xerm phone https on`.
- **Capture**: `ffmpeg` and `gnome-screenshot` (screen recording and screenshots); `pactl` for voice and computer sound.
- **Documents**: `texlive` (`pdflatex`) compiles LaTeX; LibreOffice shows Word, Excel and slide files as pages.

- **Browser links**: the installer adds `xerm-browser.desktop`. To make xerm the default browser:
  `xdg-settings set default-web-browser xerm-browser.desktop`.
- **VPN**: `sudo apt install tor` then `sudo systemctl disable --now tor` (xerm runs its own Tor), and
  `scripts/get-wireproxy.sh` (needs Go once) for WireGuard and NordVPN locations.
- **Calls**: Google Chrome, for Meet, Zoom and Teams links.
- **Clipboard from tmux**: `xclip`.

# Cutover from the old Sublime dashboard

xerm replaces `claude_dashboard.py` (status bar, spinner, dashboard window) and `agentd.service`. The cutover
is reversible: every file it changes is backed up and every service state is recorded.

## 1. Check

```
xerm cutover --check
```

Seven lines, each `ok`, `FAIL` or `skip` (could not be measured right now):

| Check | Passes when |
|---|---|
| Status bar | the daemon answers within 3 s and the Sublime client is installed |
| Ctrl+Alt+D opens xerm | the key is mapped to xerm and raising the window takes under 300 ms |
| Click an agent to open it | `subl` is on PATH |
| One notification per change | `XERM_NOTIFY=1` and `agentd` is not also running |
| Send file or selection to an agent | `workspace.py` still provides the command |
| Idle CPU and memory | the daemon uses no more than the old dashboard (or fits 40 MB and 3% when the old one is off) |
| "xerm not running" state | the Sublime client shows it when the daemon is down |

Before the cutover some lines fail by design; they are what the next step fixes. The window is raised to time it.

## 2. Apply

```
xerm cutover --apply
```

It asks first (`--yes` skips the question), requires `xerm.service` to be running, then:

1. sets `XERM_NOTIFY=1` in `~/.config/xerm/env`;
2. copies `xerm_client.py` into Sublime's `Packages/User`, points Ctrl+Alt+D and the command palette entry at
   `xerm_focus`, removes the browser-dashboard entries;
3. renames `claude_dashboard.py` to `claude_dashboard.py.xerm-disabled`;
4. installs the usage tap into each Claude account;
5. stops and disables `agentd.service` (last, once everything else worked).

If any step fails, the earlier ones are undone. Running it twice does nothing. Restart Sublime Text once so it
loads the client, then run `xerm cutover --check` again.

`claude_edits.py` (edit highlighting) and the drop-in heartbeat writes in `workspace.py` are untouched.

## 3. Roll back

```
xerm cutover --rollback
```

Restores the key map, command palette, old dashboard, `env` file and `agentd.service` (enabled and running again
if it was). Backups live in `~/.local/share/xerm/cutover/`.

## After a week

Once you are happy, delete `claude_dashboard.py.xerm-disabled` and the old `agentd` unit by hand. xerm never
deletes them.

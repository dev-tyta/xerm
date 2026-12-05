# Add your own agent to the Board

xerm shows any tool that writes one small JSON file to `~/.agent-tracker/`. No plugin, no daemon change.
Claude Code is read natively; everything else (Codex, Gemini CLI, OpenCode, your own scripts) can use this.

## The file

`~/.agent-tracker/<id>.json`, rewritten whenever the state changes (write a temp file and rename it):

| Field | Required | Meaning |
| --- | --- | --- |
| `cwd` | yes | The project folder. The Board names the agent after it. |
| `status` | yes | `working`, `waiting` (needs the user), `done` or `idle`. Anything else counts as `idle`. |
| `id` | no | Letters, digits, `.`, `_`, `-`, up to 80 characters. Defaults to the file name. |
| `agent` | no | A label such as `codex`. Defaults to `agent`. |
| `now` | no | What it is doing, or what it is asking. Shown on the Board. |
| `title`, `prompt`, `text` | no | Task title, the original request, the last message. |
| `branch` | no | Git branch. |
| `resume` | no | A command that resumes the session. |
| `tool_calls` | no | A counter shown on the Board. |
| `tasks` | no | A list of `{"subject": "...", "status": "pending" or "in_progress" or "completed"}`. |
| `updated` | no | Unix time in seconds. Defaults to the file's modification time. |

Rules the daemon applies: files older than the history window (12 hours) are ignored, and a `working` agent that has not updated for a while is shown as waiting, so keep `updated` fresh.

## Try it

```bash
examples/dropin/report.sh my-run ~/code/shop waiting "Run the migration?" "Add orders table"
xerm status
```

`examples/dropin/report.py` does the same from Python. Any language works: it is just a file write.

## What drop-ins do not get

They appear on the Board with their status, text and tasks. Approving from the Board, the live terminal and cost/context figures need the agent to run in tmux and be a supported agent. Adding more is on the [roadmap](../ROADMAP.md).

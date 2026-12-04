# Security

xerm runs on your machine and can approve prompts for coding agents, drive a browser with your logins, and open a phone page on
your tailnet. Treat reports about any of that seriously.

**Please report vulnerabilities privately** through GitHub's "Report a vulnerability" button on the Security tab, not in a public
issue. Include what you did, what you expected, and what happened. You will get an answer within a few days.

Things xerm promises, and that count as bugs if broken:
- An agent never uses the browser without your permission (Allow once, Always, Never), and you can pause it.
- Dangerous permission prompts are never approved in bulk, from the phone, or by a task.
- Logins imported from Chrome are kept only in your own files, encrypted with a key in your desktop keyring, and wiped once used.
- Nothing is sent to an outside service without your say-so.

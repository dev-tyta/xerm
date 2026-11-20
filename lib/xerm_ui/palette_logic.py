"""Ranking for the command palette (no GTK): which actions match what was typed, best first."""


def score(query, text):
    """0 = no match. Higher is better: a prefix beats a word start, a substring beats scattered letters, earlier beats later."""
    q, t = query.lower().strip(), text.lower()
    if not q:
        return 1
    if t == q:
        return 1000
    if t.startswith(q):
        return 800 - len(t)
    for i, ch in enumerate(t):
        if t[i:].startswith(q) and (i == 0 or not t[i - 1].isalnum()):
            return 600 - i
    i = t.find(q)
    if i >= 0:
        return 400 - i
    pos = 0  # every typed letter appears in order
    gaps = 0
    for ch in q:
        j = t.find(ch, pos)
        if j < 0:
            return 0
        gaps += j - pos
        pos = j + 1
    return max(1, 200 - gaps)


def rank(query, items, limit=12):
    """items: dicts with title (and optional hint, keywords). Returns the best matches, best first."""
    out = []
    for it in items:
        s = max(score(query, it["title"]), score(query, it.get("keywords", "")) // 2, score(query, it.get("hint", "")) // 3)
        if s:
            out.append((s, it))
    out.sort(key=lambda x: (-x[0], x[1]["title"]))
    return [it for _s, it in out[:limit]]

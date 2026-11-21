"""Which sidebar entries show, and in what order (no GTK; unit-tested). Board always stays: it is the way home."""

ALWAYS = "board"


def arrange(keys, order, hidden):
    """(shown, all_in_order): `order` is what the user arranged (unknown keys ignored, new sections appended), `hidden` what they turned off."""
    seq = [k for k in order if k in keys]
    seq += [k for k in keys if k not in seq]
    return [k for k in seq if k == ALWAYS or k not in hidden], seq


def move(seq, key, delta):
    """`seq` with `key` moved `delta` places (clamped at the ends)."""
    s = list(seq)
    if key not in s:
        return s
    i = s.index(key)
    j = max(0, min(len(s) - 1, i + delta))
    s.insert(j, s.pop(i))
    return s


def place(shown, hidden_seq, key, index):
    """The whole order after `key` is dropped at `index` among the entries that are showing (hidden ones keep their order, at the end)."""
    rest = [k for k in shown if k != key]
    rest.insert(max(0, min(index, len(rest))), key)
    return rest + [k for k in hidden_seq if k not in rest]

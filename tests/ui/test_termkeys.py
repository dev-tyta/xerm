import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk
from xerm_ui import agent_logic as al
from xerm_ui import termkeys as tk

CTRL, SHIFT = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK


class Term:
    def __init__(self, selected): self.selected, self.log = selected, []
    def get_has_selection(self): return self.selected
    def copy_clipboard(self): self.log.append("copy")
    def unselect_all(self): self.selected = False; self.log.append("unselect")
    def paste_clipboard(self): self.log.append("paste")


class Ev:
    def __init__(self, key, state): self.keyval, self.state = getattr(Gdk, "KEY_" + key), state


class Keys(unittest.TestCase):
    def test_ctrl_c_copies_only_with_a_selection(self):
        t = Term(True)
        self.assertTrue(tk.handle(t, Ev("c", CTRL), kind=lambda: ""))
        self.assertEqual(t.log, ["copy", "unselect"])
        t = Term(False)
        self.assertFalse(tk.handle(t, Ev("c", CTRL), kind=lambda: ""))  # nothing selected: ^C reaches the program
        self.assertEqual(t.log, [])

    def test_ctrl_shift_c_and_v_always_work(self):
        self.assertTrue(tk.handle(Term(False), Ev("C", CTRL | SHIFT), kind=lambda: ""))
        t = Term(False)
        self.assertTrue(tk.handle(t, Ev("V", CTRL | SHIFT), kind=lambda: "image"))
        self.assertEqual(t.log, ["paste"])

    def test_ctrl_v_pastes_text_but_lets_an_image_reach_the_agent(self):
        t = Term(False)
        self.assertTrue(tk.handle(t, Ev("v", CTRL), kind=lambda: "text"))
        self.assertEqual(t.log, ["paste"])
        t = Term(False)
        self.assertFalse(tk.handle(t, Ev("v", CTRL), kind=lambda: "image"))
        self.assertFalse(tk.handle(t, Ev("v", CTRL), kind=lambda: ""))
        self.assertEqual(t.log, [])

    def test_ctrl_v_with_copied_files_pastes_their_paths(self):
        got = []
        t = Term(False)
        self.assertTrue(tk.handle(t, Ev("v", CTRL), kind=lambda: "files", paste_files=lambda: got.append(1)))
        self.assertEqual((got, t.log), ([1], []))

    def test_other_keys_and_alt_are_untouched(self):
        self.assertFalse(tk.handle(Term(True), Ev("a", CTRL), kind=lambda: "text"))
        self.assertFalse(tk.handle(Term(True), Ev("c", 0), kind=lambda: "text"))
        self.assertFalse(tk.handle(Term(True), Ev("c", CTRL | Gdk.ModifierType.MOD1_MASK), kind=lambda: "text"))

    def test_tmux_clipboard_settings(self):
        cmds = al.tmux_clipboard_cmds({"DISPLAY": ":0", "XAUTHORITY": "/home/u/.Xauthority"})
        self.assertIn(["tmux", "set-environment", "-g", "DISPLAY", ":0"], cmds)
        self.assertIn(["tmux", "set-option", "-g", "set-clipboard", "on"], cmds)
        self.assertIn(["tmux", "set-option", "-s", "copy-command", "xclip -selection clipboard -in"], cmds)
        for table in ("copy-mode", "copy-mode-vi"):
            for key in ("MouseDragEnd1Pane", "C-c", "y", "Enter"):
                self.assertIn(["tmux", "bind-key", "-T", table, key, "send-keys", "-X", "copy-pipe-and-cancel", "xclip -selection clipboard -in"], cmds)
        self.assertFalse(any(c[3:4] == ["WAYLAND_DISPLAY"] for c in cmds))


if __name__ == "__main__":
    unittest.main()

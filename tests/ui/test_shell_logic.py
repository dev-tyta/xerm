import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import shell_logic as sl


class ShellLogic(unittest.TestCase):
    def test_find_venv_in_the_folder_or_a_parent(self):
        with tempfile.TemporaryDirectory() as d:
            sub = os.path.join(d, "app", "pkg")
            os.makedirs(sub)
            self.assertIsNone(sl.find_venv(sub, levels=3))
            os.makedirs(os.path.join(d, "app", ".venv", "bin"))
            open(os.path.join(d, "app", ".venv", "bin", "activate"), "w").close()
            self.assertEqual(sl.find_venv(sub), os.path.join(d, "app", ".venv"))
            self.assertEqual(sl.find_venv(os.path.join(d, "app")), os.path.join(d, "app", ".venv"))

    def test_the_rc_file_activates_the_venv_for_real(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".venv", "bin"))
            with open(os.path.join(d, ".venv", "bin", "activate"), "w") as f:
                f.write('export VIRTUAL_ENV="%s/.venv"\n' % d)
            rc = os.path.join(d, "rc")
            open(rc, "w").write(sl.RC.replace('"$HOME/.bashrc"', '"/nonexistent"'))
            out = subprocess.run(["bash", "--rcfile", rc, "-i", "-c", 'echo "VENV=$VIRTUAL_ENV"'], cwd=os.path.join(d), capture_output=True, text=True).stdout
            self.assertIn("VENV=%s/.venv" % d, out)

    def test_bash_gets_the_rc_and_other_shells_start_plainly(self):
        os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
        a = sl.shell_argv("/bin/bash")
        self.assertEqual(a[1], "--rcfile")
        self.assertEqual(os.stat(a[2]).st_mode & 0o777, 0o600)
        self.assertEqual(sl.shell_argv("/bin/sh"), ["/bin/sh", "-i"])
        self.assertEqual(sl.shell_argv("/no/such/shell")[0], "/bin/bash")

    def test_start_dir_title_and_trim(self):
        self.assertEqual(sl.start_dir("/no/such/dir"), os.path.expanduser("~"))
        self.assertEqual(sl.title(os.path.expanduser("~/proj")), "~/proj")
        self.assertEqual(sl.title("/opt/x"), "/opt/x")
        self.assertEqual(sl.trim_order(["a", "b", "c", "d", "e", "f"]), ["a", "b"])
        self.assertEqual(sl.trim_order(["a"]), [])


if __name__ == "__main__":
    unittest.main()

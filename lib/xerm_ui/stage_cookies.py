"""python3 -m xerm_ui.stage_cookies <profile id>: read that profile's Chrome cookies and stage them for the Chromium browser, which
takes them over and deletes the file. Exit 0 on success, 1 otherwise (a missing Chrome folder, a locked keyring)."""
import os
import sys

from . import browser_import as bi, browser_store as bs


def main(argv):
    pid = argv[1] if len(argv) > 1 else ""
    p = next((x for x in bs.profiles() if x["id"] == pid), None)
    if not p or not p.get("chrome"):
        return 1
    try:
        cookies = bi.read_cookies(os.path.join(bi.CHROME_DIR, p["chrome"]), bi.chrome_key())
    except Exception as e:  # no Chrome folder, a locked keyring
        print("could not read Chrome: %s" % e, file=sys.stderr)
        return 1
    bs.stage_cookies(pid, cookies)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

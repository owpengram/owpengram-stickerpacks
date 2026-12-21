"""Checks pack folders or zips against FORMAT.md.

    python -I tools/check.py dist/owpengram-animals-v1.zip packs/owpengram-animals ...

Exit code 1 when any pack fails. Use it on a pack someone sent you before you
install it on a server.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import packlib  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    bad = 0
    for p in sys.argv[1:]:
        m, errs = packlib.check_pack(p)
        if errs:
            bad += 1
            print(f"[FAIL] {p}")
            for e in errs[:100]:
                print("   ", e)
            continue
        items = sum(len(s["items"]) for s in m["sets"])
        print(f"[ OK ] {p}: {m['pack_id']} v{m['version']} ({m['kind']}), {len(m['sets'])} set(s), {items} items")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

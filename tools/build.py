"""Checks the packs under packs/ and writes dist/<pack_id>-v<version>.zip.

    python -I tools/build.py                 every pack in packs/
    python -I tools/build.py owpengram-animals
    python -I tools/build.py -o C:/tmp/out    another output folder
    python -I tools/build.py --check-only     check, write nothing

A pack is checked against FORMAT.md (tools/packlib.py) and against the newest
archive of the same pack already in the output folder: same version with a
different pack.json, a lower version, or a document_id whose file changed are
errors. The export is deterministic: an unchanged pack gives a byte-identical
archive.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import packlib  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def latest_release(outdir, pack_id):
    best = None
    for p in glob.glob(os.path.join(outdir, f"{pack_id}-v*.zip")):
        m = re.match(rf"^{re.escape(pack_id)}-v(\d+)\.zip$", os.path.basename(p))
        if m and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), p)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("packs", nargs="*")
    ap.add_argument("-o", "--out", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--packs-dir", default=os.path.join(ROOT, "packs"))
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    ids = a.packs or sorted(d for d in os.listdir(a.packs_dir) if os.path.isfile(os.path.join(a.packs_dir, d, "pack.json")))
    os.makedirs(a.out, exist_ok=True)
    failed = 0
    for pid in ids:
        folder = os.path.join(a.packs_dir, pid)
        m, errs = packlib.check_pack(folder)
        if m and m.get("pack_id") != pid:
            errs.append(f"folder {pid} holds pack_id {m.get('pack_id')}")
        prev = latest_release(a.out, pid)
        if m and prev:
            with zipfile.ZipFile(prev[1]) as z:
                old_raw = z.read(packlib.MANIFEST)
            with open(os.path.join(folder, packlib.MANIFEST), "rb") as fh:
                new_raw = fh.read()
            import json
            errs += packlib.compare_versions(json.loads(old_raw), m, old_raw, new_raw)
        if errs:
            failed += 1
            print(f"[FAIL] {pid}")
            for e in errs[:50]:
                print("   ", e)
            if len(errs) > 50:
                print(f"    ... {len(errs) - 50} more")
            continue
        n_items = sum(len(s["items"]) for s in m["sets"])
        extra = ""
        if m["kind"] == "system":
            extra = f", {len(m.get('documents', []))} loose documents, {len(m.get('reactions', []))} reactions, {len(m.get('effects', []))} effects"
        if a.check_only:
            print(f"[ OK ] {pid} v{m['version']}: {len(m['sets'])} set(s), {n_items} items{extra}")
            continue
        out = os.path.join(a.out, f"{pid}-v{m['version']}.zip")
        if os.path.isfile(out):
            # a released version never changes: same version must give the same bytes
            tmp = out + ".new"
            packlib.build_zip(folder, tmp)
            if packlib.sha256_file(tmp) != packlib.sha256_file(out):
                os.remove(tmp)
                failed += 1
                print(f"[FAIL] {pid}: files changed but version is still {m['version']}: bump it")
                continue
            os.replace(tmp, out)
        else:
            packlib.build_zip(folder, out)
        _, zerrs = packlib.check_pack(out)
        if zerrs:
            failed += 1
            print(f"[FAIL] {pid}: the written archive does not check: {zerrs[:5]}")
            continue
        print(f"[ OK ] {pid} v{m['version']}: {len(m['sets'])} set(s), {n_items} items{extra}")
        print(f"       {out}  {os.path.getsize(out)} bytes  sha256 {packlib.sha256_file(out)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

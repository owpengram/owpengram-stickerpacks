"""Tests of the checker on this repository's own packs: every pack passes, and
broken copies of a pack are refused.

    python -I tools/test_packlib.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import packlib  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS = os.path.join(ROOT, "packs")


def pack_dirs():
    return sorted(os.path.join(PACKS, d) for d in os.listdir(PACKS)
                  if os.path.isfile(os.path.join(PACKS, d, packlib.MANIFEST)))


class PackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="packtest-")
        self.src = pack_dirs()[0]
        self.dir = os.path.join(self.tmp, "p")
        shutil.copytree(self.src, self.dir)
        with open(os.path.join(self.dir, packlib.MANIFEST), encoding="utf-8") as fh:
            self.m = json.load(fh)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self):
        with open(os.path.join(self.dir, packlib.MANIFEST), "wb") as fh:
            fh.write(packlib.dump_manifest(self.m))

    def errors(self, path=None):
        _, errs = packlib.check_pack(path or self.dir)
        return errs

    def item(self, i=0):
        return self.m["sets"][0]["items"][i]

    def assertRefused(self, needle, path=None):
        errs = self.errors(path)
        self.assertTrue(any(needle in e for e in errs), f"no error containing {needle!r} in {errs[:5]}")

    def test_every_pack_passes(self):
        for d in pack_dirs():
            with self.subTest(pack=os.path.basename(d)):
                self.assertEqual(packlib.check_pack(d)[1], [])

    def test_canonical_manifest_bytes(self):
        for d in pack_dirs():
            with open(os.path.join(d, packlib.MANIFEST), "rb") as fh:
                raw = fh.read()
            self.assertEqual(raw, packlib.dump_manifest(json.loads(raw)), d)

    def test_changed_file_is_refused(self):
        p = os.path.join(self.dir, *self.item()["file"].split("/"))
        with open(p, "r+b") as fh:
            fh.seek(100)
            b = fh.read(1)
            fh.seek(100)
            fh.write(bytes([b[0] ^ 0xFF]))
        self.assertRefused("sha256 does not match")

    def test_unlisted_file_is_refused(self):
        with open(os.path.join(self.dir, "stray.webm"), "wb") as fh:
            fh.write(b"x")
        self.assertRefused("not listed")

    def test_licence_file_at_root_is_allowed(self):
        with open(os.path.join(self.dir, "README.md"), "w") as fh:
            fh.write("hello")
        self.assertEqual(self.errors(), [])

    def test_oversized_file_is_refused(self):
        it = self.item()
        p = os.path.join(self.dir, *it["file"].split("/"))
        with open(p, "ab") as fh:
            fh.write(b"\0" * (300 * 1024))
        it["size"] = os.path.getsize(p)
        it["sha256"] = packlib.sha256_file(p)
        self.save()
        self.assertRefused("KB limit")

    def test_unknown_field_is_refused(self):
        self.item()["colour"] = "red"
        self.save()
        self.assertRefused("unknown field 'colour'")

    def test_duplicate_document_id_is_refused(self):
        self.item(1)["document_id"] = self.item(0)["document_id"]
        self.save()
        self.assertRefused("already used")

    def test_bad_short_name_is_refused(self):
        self.m["sets"][0]["short_name"] = "ab"
        self.save()
        self.assertRefused("short_name")

    def test_raw_attributes_only_in_system_pack(self):
        self.item()["attributes"] = []
        self.save()
        self.assertRefused("unknown field 'attributes'")

    def test_wrong_dimensions_are_refused(self):
        self.item()["width"] += 1
        self.save()
        self.assertRefused("pack.json says")

    def test_version_rules(self):
        raw = packlib.dump_manifest(self.m)
        new = json.loads(raw)
        new["sets"][0]["title"] = "Other"
        self.assertTrue(any("bump it" in e for e in packlib.compare_versions(self.m, new, raw, packlib.dump_manifest(new))))
        new["version"] += 1
        self.assertEqual(packlib.compare_versions(self.m, new, raw, packlib.dump_manifest(new)), [])
        new["sets"][0]["items"][0]["sha256"] = "0" * 64
        self.assertTrue(any("new document_id" in e for e in packlib.compare_versions(self.m, new, raw, packlib.dump_manifest(new))))
        new["version"] = self.m["version"] - 1 if self.m["version"] > 1 else 0
        self.assertTrue(packlib.compare_versions(self.m, new, raw, packlib.dump_manifest(new)))

    def test_zip_is_deterministic_and_checks(self):
        a, b = os.path.join(self.tmp, "a.zip"), os.path.join(self.tmp, "b.zip")
        packlib.build_zip(self.dir, a)
        packlib.build_zip(self.dir, b)
        self.assertEqual(packlib.sha256_file(a), packlib.sha256_file(b))
        self.assertEqual(self.errors(a), [])
        with zipfile.ZipFile(a) as z:
            self.assertEqual(z.namelist()[0], packlib.MANIFEST)


if __name__ == "__main__":
    unittest.main(verbosity=1)

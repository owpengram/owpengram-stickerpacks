"""Reference checker for the OwpenGram sticker / emoji pack format (FORMAT.md).

The same file is in owpengram-stickerpacks, owpengram-emojipacks and the
local-only system pack folder; keep the copies identical.

    check_pack(source)  -> (manifest, [errors])   source = folder or .zip
    build_zip(folder, out_path)                     deterministic archive

Needs Python 3.9+, Pillow (image sizes) and ffprobe on PATH (WebM checks).
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import zipfile
from datetime import datetime

FORMAT_VERSION = 1
MANIFEST = "pack.json"
KB = 1024
MAX_ARCHIVE = 512 * 1024 * 1024
MAX_LOOSE_DOC = 512 * KB
MAX_THUMB = 32 * KB
MAX_THUMB_SIDE = 128
INT64_MAX = 2 ** 63 - 1
INT64_MIN = -(2 ** 63)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SHORT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
HEX_RE = re.compile(r"^(?:[0-9a-f]{2})*$")
EXTRA_ROOT_RE = re.compile(r"^(LICENSE|ATTRIBUTION|NOTICE|README)[A-Za-z0-9_.-]*\.(txt|md)$", re.I)

PACK_KINDS = ("stickers", "emoji", "system")
SET_TYPES = ("stickers", "masks", "emoji")
SET_FORMATS = {
    "video": ("video/webm",),
    "animated": ("application/x-tgsticker",),
    "static": ("image/webp", "image/png"),
}
SYSTEM_KEYS_FIXED = {
    "animated_emoji", "animated_emoji_animations", "emoji_generic_animations",
    "premium_gifts", "ton_gifts", "emoji_default_statuses", "emoji_default_topic_icons",
}
DICE = {"\U0001f3b2", "\U0001f3af", "\U0001f3c0", "\u26bd", "\U0001f3b3", "\U0001f3b0"}

# (set type group, format) -> (max bytes, pixel rule, max seconds, max fps)
LIMITS = {
    ("sticker", "video"): (256 * KB, "512", 3.0, 30),
    ("sticker", "animated"): (64 * KB, "lottie512", 3.0, 60),
    ("sticker", "static"): (512 * KB, "512", None, None),
    ("emoji", "video"): (64 * KB, "100", 3.0, 30),
    ("emoji", "animated"): (64 * KB, "lottie_emoji", 3.0, 60),
    ("emoji", "static"): (128 * KB, "100", None, None),
}

PACK_KEYS = {"format", "pack_id", "kind", "name", "version", "author", "description", "license",
             "license_note", "homepage", "sets", "documents", "reactions", "effects"}
SET_KEYS = {"id", "access_hash", "short_name", "title", "type", "format", "official", "free",
            "text_color", "featured", "featured_order", "installed_by_default", "thumb_document_id",
            "system_key", "items"}
DOC_KEYS = {"document_id", "access_hash", "name", "file", "sha256", "size", "mime", "width", "height",
            "duration", "thumb", "thumb_sha256", "date"}
ITEM_KEYS = DOC_KEYS | {"emoji", "alt", "keywords", "mask_coords"}
RAW_KEYS = {"attributes", "inline_thumbs", "file_reference"}
REACTION_KEYS = {"reaction", "title", "inactive", "premium", "static_icon", "appear_animation",
                 "select_animation", "activate_animation", "effect_animation", "around_animation",
                 "center_icon"}
REACTION_REQUIRED = ("static_icon", "appear_animation", "select_animation", "activate_animation",
                     "effect_animation")
EFFECT_KEYS = {"id", "emoticon", "static_icon", "effect_sticker", "effect_animation", "premium_required"}
RAW_ATTR_TYPES = {"DocumentAttributeImageSize", "DocumentAttributeAnimated", "DocumentAttributeSticker",
                  "DocumentAttributeCustomEmoji", "DocumentAttributeVideo", "DocumentAttributeFilename",
                  "DocumentAttributeAudio"}
INLINE_THUMB_TYPES = {"PhotoPathSize", "PhotoStrippedSize", "PhotoCachedSize"}


# ---------------------------------------------------------------- sources

class Source:
    """A pack as a folder or a zip: names() and read(name)."""

    def __init__(self, path: str):
        self.path = path
        self.zip = None
        if os.path.isfile(path):
            self.zip = zipfile.ZipFile(path)

    def names(self) -> list[str]:
        if self.zip:
            return [i.filename for i in self.zip.infolist() if not i.is_dir()]
        out = []
        for root, _, files in os.walk(self.path):
            for f in files:
                rel = os.path.relpath(os.path.join(root, f), self.path).replace(os.sep, "/")
                out.append(rel)
        return sorted(out)

    def read(self, name: str) -> bytes:
        if self.zip:
            return self.zip.read(name)
        with open(os.path.join(self.path, *name.split("/")), "rb") as fh:
            return fh.read()

    def close(self):
        if self.zip:
            self.zip.close()


# ---------------------------------------------------------------- media probes

def sniff_mime(data: bytes) -> str:
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    if data[:2] == b"\x1f\x8b":
        return "application/x-tgsticker"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return "application/octet-stream"


def lottie_info(data: bytes):
    """(w, h, seconds, fps) of a .tgs, or raises ValueError."""
    raw = gzip.decompress(data)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("unpacked Lottie over 8 MB")
    j = json.loads(raw)
    w, h, fr = int(j.get("w", 0)), int(j.get("h", 0)), float(j.get("fr", 0))
    ip, op = float(j.get("ip", 0)), float(j.get("op", 0))
    if w <= 0 or h <= 0 or fr <= 0:
        raise ValueError("Lottie without w/h/fr")
    return w, h, (op - ip) / fr, fr


def image_size(data: bytes):
    from PIL import Image  # noqa: local import keeps the module importable without Pillow
    with Image.open(io.BytesIO(data)) as im:
        return im.size


_ffprobe = shutil.which("ffprobe")


def webm_info(data: bytes, tmpdir: str):
    """dict(codec, width, height, duration, fps, audio) via ffprobe."""
    if not _ffprobe:
        raise RuntimeError("ffprobe not found on PATH")
    os.makedirs(tmpdir, exist_ok=True)
    p = os.path.join(tmpdir, "probe.webm")
    with open(p, "wb") as fh:
        fh.write(data)
    out = subprocess.run([_ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", p],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    v = [s for s in j.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in j.get("streams", []) if s.get("codec_type") == "audio"]
    if not v:
        raise ValueError("no video stream")
    s = v[0]
    num, _, den = s.get("r_frame_rate", "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0
    dur = float(j.get("format", {}).get("duration") or s.get("duration") or 0)
    return {"codec": s.get("codec_name"), "width": int(s.get("width", 0)), "height": int(s.get("height", 0)),
            "duration": dur, "fps": fps, "audio": bool(a)}


# ---------------------------------------------------------------- manifest checks

def _is_int64(v, positive=False):
    if isinstance(v, bool) or not isinstance(v, int):
        return False
    if positive:
        return 0 < v <= INT64_MAX
    return INT64_MIN <= v <= INT64_MAX


def _rel_ok(p):
    if not isinstance(p, str) or not p or "\\" in p or ":" in p or p.startswith("/"):
        return False
    parts = p.split("/")
    return all(x not in ("", ".", "..") for x in parts)


def _unknown(obj, allowed, where, errs):
    for k in obj:
        if k not in allowed:
            errs.append(f"{where}: unknown field {k!r}")


def _blen(s):
    return len(s.encode("utf-8"))


def check_manifest(m, errs):
    """Structure rules of FORMAT.md sections 2-4 and 6 (no file access)."""
    if not isinstance(m, dict):
        errs.append("pack.json is not an object")
        return
    _unknown(m, PACK_KEYS, "pack", errs)
    if m.get("format") != FORMAT_VERSION:
        errs.append(f"format must be {FORMAT_VERSION}")
    if not isinstance(m.get("pack_id"), str) or not ID_RE.match(m["pack_id"]):
        errs.append("pack_id must be 1-64 chars of a-z 0-9 - _")
    kind = m.get("kind")
    if kind not in PACK_KINDS:
        errs.append(f"kind must be one of {PACK_KINDS}")
    name = m.get("name")
    if not isinstance(name, str) or not name.strip() or _blen(name) > 64:
        errs.append("name must be 1-64 bytes")
    v = m.get("version")
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        errs.append("version must be an integer >= 1")
    for k, lim in (("author", 128), ("description", 512), ("homepage", 256), ("license_note", 1024)):
        if k in m and (not isinstance(m[k], str) or _blen(m[k]) > lim):
            errs.append(f"{k} must be a string of at most {lim} bytes")
    lic = m.get("license")
    if not isinstance(lic, str) or not re.match(r"^[A-Za-z0-9.+-]{2,64}$", lic):
        errs.append("license must be an SPDX id or 'proprietary'")
    system = kind == "system"
    if not system:
        for k in ("documents", "reactions", "effects"):
            if k in m:
                errs.append(f"{k} is only allowed in a system pack")
    sets = m.get("sets")
    if not isinstance(sets, list) or (not sets and not system) or len(sets) > 200:
        errs.append("sets must be a list of 1-200 sets")
        sets = []

    doc_ids, set_ids, short_names, system_keys = {}, set(), set(), set()
    files = {}

    def check_doc(d, where, item: bool, set_type=None, set_format=None):
        allowed = (ITEM_KEYS if item else DOC_KEYS) | (RAW_KEYS if system else set())
        if not isinstance(d, dict):
            errs.append(f"{where}: not an object")
            return
        _unknown(d, allowed, where, errs)
        did = d.get("document_id")
        if not _is_int64(did, positive=True):
            errs.append(f"{where}: document_id must be an int64 > 0")
        elif did in doc_ids:
            errs.append(f"{where}: document_id {did} already used by {doc_ids[did]}")
        else:
            doc_ids[did] = where
        if not _is_int64(d.get("access_hash")):
            errs.append(f"{where}: access_hash must be an int64")
        if "name" in d and (not isinstance(d["name"], str) or _blen(d["name"]) > 128):
            errs.append(f"{where}: name must be at most 128 bytes")
        f = d.get("file")
        if not _rel_ok(f):
            errs.append(f"{where}: file must be a relative path inside the pack")
        elif f in files:
            errs.append(f"{where}: file {f} already listed by {files[f]}")
        else:
            files[f] = where
        if not isinstance(d.get("sha256"), str) or not SHA_RE.match(d["sha256"]):
            errs.append(f"{where}: sha256 must be 64 lowercase hex chars")
        sz = d.get("size")
        if isinstance(sz, bool) or not isinstance(sz, int) or sz <= 0:
            errs.append(f"{where}: size must be a positive integer")
        mime = d.get("mime")
        allowed_mimes = [x for v in SET_FORMATS.values() for x in v]
        if mime not in allowed_mimes:
            errs.append(f"{where}: mime {mime!r} is not one of {allowed_mimes}")
        elif set_format and mime not in SET_FORMATS.get(set_format, ()):
            errs.append(f"{where}: mime {mime} does not match the set format {set_format}")
        for k in ("width", "height"):
            x = d.get(k)
            if isinstance(x, bool) or not isinstance(x, int) or not 1 <= x <= 4096:
                errs.append(f"{where}: {k} must be 1-4096")
        if mime == "video/webm":
            du = d.get("duration")
            if isinstance(du, bool) or not isinstance(du, (int, float)) or du <= 0:
                errs.append(f"{where}: duration (seconds > 0) is required for WebM")
        elif "duration" in d:
            errs.append(f"{where}: duration is only for WebM")
        if ("thumb" in d) != ("thumb_sha256" in d):
            errs.append(f"{where}: thumb and thumb_sha256 go together")
        if "thumb" in d:
            t = d["thumb"]
            if not _rel_ok(t):
                errs.append(f"{where}: thumb must be a relative path inside the pack")
            elif t in files:
                errs.append(f"{where}: thumb {t} already listed by {files[t]}")
            else:
                files[t] = where + " (thumb)"
            if not isinstance(d.get("thumb_sha256"), str) or not SHA_RE.match(d["thumb_sha256"]):
                errs.append(f"{where}: thumb_sha256 must be 64 lowercase hex chars")
        if "date" in d:
            try:
                datetime.fromisoformat(str(d["date"]).replace("Z", "+00:00"))
            except ValueError:
                errs.append(f"{where}: date must be RFC 3339")
        if system:
            if "attributes" in d:
                a = d["attributes"]
                if not isinstance(a, list) or any(not isinstance(x, dict) or x.get("_") not in RAW_ATTR_TYPES for x in a):
                    errs.append(f"{where}: attributes must be a list of {sorted(RAW_ATTR_TYPES)}")
            if "inline_thumbs" in d:
                t = d["inline_thumbs"]
                if not isinstance(t, list) or any(
                        not isinstance(x, dict) or x.get("_") not in INLINE_THUMB_TYPES
                        or not isinstance(x.get("bytes"), str) or not HEX_RE.match(x["bytes"]) for x in t):
                    errs.append(f"{where}: inline_thumbs must be PhotoPathSize/StrippedSize/CachedSize with hex bytes")
            if "file_reference" in d and (not isinstance(d["file_reference"], str) or not HEX_RE.match(d["file_reference"])):
                errs.append(f"{where}: file_reference must be hex")
        if item:
            em = d.get("emoji")
            if not isinstance(em, list) or not 1 <= len(em) <= 20 or any(
                    not isinstance(e, str) or not e or _blen(e) > 32 or e.strip() != e for e in em):
                errs.append(f"{where}: emoji must be a list of 1-20 emoji")
            elif len(set(em)) != len(em):
                errs.append(f"{where}: emoji lists one emoji twice")
            if "alt" in d and (not isinstance(d["alt"], str) or not d["alt"] or _blen(d["alt"]) > 64):
                errs.append(f"{where}: alt must be 1-64 bytes")
            kw = d.get("keywords", [])
            if not isinstance(kw, list) or len(kw) > 20 or any(
                    not isinstance(k, str) or not k.strip() or len(k) > 32 or k != k.lower() for k in kw):
                errs.append(f"{where}: keywords must be 0-20 lower-case words of 1-32 chars")
            if "mask_coords" in d:
                mc = d["mask_coords"]
                if set_type != "masks":
                    errs.append(f"{where}: mask_coords only in masks sets")
                elif not isinstance(mc, dict) or set(mc) != {"n", "x", "y", "zoom"} or mc.get("n") not in (0, 1, 2, 3):
                    errs.append(f"{where}: mask_coords must be {{n:0-3,x,y,zoom}}")

    for si, s in enumerate(sets):
        where = f"sets[{si}]"
        if not isinstance(s, dict):
            errs.append(f"{where}: not an object")
            continue
        _unknown(s, SET_KEYS, where, errs)
        sn = s.get("short_name")
        if isinstance(sn, str):
            where = f"set {sn}"
        if not isinstance(sn, str) or not SHORT_RE.match(sn) or "__" in sn or sn.endswith("_"):
            errs.append(f"{where}: short_name must be 5-32 chars A-Z a-z 0-9 _, start with a letter")
        elif sn.lower() in short_names:
            errs.append(f"{where}: short_name listed twice")
        else:
            short_names.add(sn.lower())
        sid = s.get("id")
        if not _is_int64(sid, positive=True):
            errs.append(f"{where}: id must be an int64 > 0")
        elif sid in set_ids:
            errs.append(f"{where}: set id {sid} listed twice")
        else:
            set_ids.add(sid)
        if not _is_int64(s.get("access_hash")):
            errs.append(f"{where}: access_hash must be an int64")
        t = s.get("title")
        if not isinstance(t, str) or not t.strip() or _blen(t) > 64:
            errs.append(f"{where}: title must be 1-64 bytes")
        st = s.get("type")
        if st not in SET_TYPES:
            errs.append(f"{where}: type must be one of {SET_TYPES}")
        elif kind == "stickers" and st == "emoji":
            errs.append(f"{where}: a stickers pack cannot hold an emoji set")
        elif kind == "emoji" and st != "emoji":
            errs.append(f"{where}: an emoji pack holds only emoji sets")
        sf = s.get("format")
        if sf not in SET_FORMATS:
            errs.append(f"{where}: format must be video, animated or static")
        for k in ("official", "free", "text_color", "featured", "installed_by_default"):
            if k in s and not isinstance(s[k], bool):
                errs.append(f"{where}: {k} must be true/false")
        if st != "emoji":
            for k in ("free", "text_color"):
                if k in s:
                    errs.append(f"{where}: {k} is only for emoji sets")
        if "featured_order" in s and (isinstance(s["featured_order"], bool) or not isinstance(s["featured_order"], int)):
            errs.append(f"{where}: featured_order must be an integer")
        sk = s.get("system_key")
        if sk not in (None, ""):
            if not system:
                errs.append(f"{where}: system_key is only allowed in a system pack")
            elif not (sk in SYSTEM_KEYS_FIXED or (sk.startswith("dice:") and sk[5:] in DICE)):
                errs.append(f"{where}: unknown system_key {sk!r}")
            elif sk in system_keys:
                errs.append(f"{where}: system_key {sk} listed twice")
            else:
                system_keys.add(sk)
            if s.get("featured"):
                errs.append(f"{where}: a system set is never featured")
        items = s.get("items")
        cap = 2000 if sk else (200 if st == "emoji" else 120)
        if not isinstance(items, list) or not 1 <= len(items) <= cap:
            errs.append(f"{where}: items must be a list of 1-{cap}")
            items = []
        shas = {}
        ids_here = set()
        for ii, it in enumerate(items):
            iw = f"{where} item {ii}"
            check_doc(it, iw, True, st, sf)
            if isinstance(it, dict):
                ids_here.add(it.get("document_id"))
                h = it.get("sha256")
                if h in shas and not sk:  # Telegram's own system sets do repeat files
                    errs.append(f"{iw}: same content as item {shas[h]}")
                shas[h] = ii
        td = s.get("thumb_document_id")
        if td is not None and td not in ids_here:
            errs.append(f"{where}: thumb_document_id {td} is not an item of the set")

    if system:
        docs = m.get("documents", [])
        if not isinstance(docs, list):
            errs.append("documents must be a list")
            docs = []
        for di, d in enumerate(docs):
            check_doc(d, f"documents[{di}]", False)
            if isinstance(d, dict) and isinstance(d.get("size"), int) and d["size"] > MAX_LOOSE_DOC:
                errs.append(f"documents[{di}]: {d['size']} bytes, over the {MAX_LOOSE_DOC // KB} KB limit")

        def ref(v, where, required):
            if v is None:
                if required:
                    errs.append(f"{where} is required")
                return
            if v not in doc_ids:
                errs.append(f"{where}: document {v} is not in the pack")

        reactions = m.get("reactions", [])
        if not isinstance(reactions, list):
            errs.append("reactions must be a list")
            reactions = []
        seen = set()
        for ri, r in enumerate(reactions):
            where = f"reactions[{ri}]"
            if not isinstance(r, dict):
                errs.append(f"{where}: not an object")
                continue
            _unknown(r, REACTION_KEYS, where, errs)
            if not isinstance(r.get("reaction"), str) or not r["reaction"]:
                errs.append(f"{where}: reaction (an emoji) is required")
            elif r["reaction"] in seen:
                errs.append(f"{where}: reaction {r['reaction']} listed twice")
            seen.add(r.get("reaction"))
            if not isinstance(r.get("title"), str):
                errs.append(f"{where}: title is required")
            for k in ("inactive", "premium"):
                if k in r and not isinstance(r[k], bool):
                    errs.append(f"{where}: {k} must be true/false")
            for k in REACTION_KEYS - {"reaction", "title", "inactive", "premium"}:
                ref(r.get(k), f"{where}.{k}", k in REACTION_REQUIRED)
        effects = m.get("effects", [])
        if not isinstance(effects, list):
            errs.append("effects must be a list")
            effects = []
        seen = set()
        for ei, e in enumerate(effects):
            where = f"effects[{ei}]"
            if not isinstance(e, dict):
                errs.append(f"{where}: not an object")
                continue
            _unknown(e, EFFECT_KEYS, where, errs)
            if not _is_int64(e.get("id"), positive=True):
                errs.append(f"{where}: id must be an int64 > 0")
            elif e["id"] in seen:
                errs.append(f"{where}: effect id {e['id']} listed twice")
            seen.add(e.get("id"))
            if not isinstance(e.get("emoticon"), str) or not e["emoticon"]:
                errs.append(f"{where}: emoticon is required")
            if "premium_required" in e and not isinstance(e["premium_required"], bool):
                errs.append(f"{where}: premium_required must be true/false")
            ref(e.get("effect_sticker"), f"{where}.effect_sticker", True)
            ref(e.get("static_icon"), f"{where}.static_icon", False)
            ref(e.get("effect_animation"), f"{where}.effect_animation", False)
    return files


# ---------------------------------------------------------------- file checks

def _check_media(d, data, where, errs, group, fmt, system, tmpdir):
    if hashlib.sha256(data).hexdigest() != d.get("sha256"):
        errs.append(f"{where}: sha256 does not match {d.get('file')}")
    if len(data) != d.get("size"):
        errs.append(f"{where}: size is {len(data)}, pack.json says {d.get('size')}")
    mime = d.get("mime")
    real = sniff_mime(data)
    if real != mime:
        errs.append(f"{where}: {d.get('file')} is {real}, pack.json says {mime}")
        return
    lim = LIMITS.get((group, fmt)) if group and fmt else None
    if lim and len(data) > lim[0]:
        errs.append(f"{where}: {d.get('file')} is {len(data) / KB:.1f} KB, over the {lim[0] // KB} KB limit")
    w = h = None
    secs = fps = None
    try:
        if mime == "application/x-tgsticker":
            w, h, secs, fps = lottie_info(data)
        elif mime in ("image/webp", "image/png"):
            w, h = image_size(data)
        elif mime == "video/webm":
            info = webm_info(data, tmpdir)
            w, h, secs, fps = info["width"], info["height"], info["duration"], info["fps"]
            if info["codec"] != "vp9":
                errs.append(f"{where}: WebM codec {info['codec']}, must be vp9")
            if info["audio"]:
                errs.append(f"{where}: WebM has an audio stream")
            du = d.get("duration")
            if isinstance(du, (int, float)) and abs(du - secs) > 0.1:
                errs.append(f"{where}: duration {du} but the file lasts {secs:.3f} s")
    except Exception as exc:  # noqa: BLE001 - report any decode failure
        errs.append(f"{where}: cannot read {d.get('file')}: {exc}")
        return
    if (w, h) != (d.get("width"), d.get("height")):
        errs.append(f"{where}: file is {w}x{h}, pack.json says {d.get('width')}x{d.get('height')}")
    if system or not lim:
        return
    rule, max_s, max_fps = lim[1], lim[2], lim[3]
    if rule == "512" and not (max(w, h) == 512 and min(w, h) >= 1):
        errs.append(f"{where}: {w}x{h}, one side must be 512 and the other <= 512")
    if rule == "100" and (w, h) != (100, 100):
        errs.append(f"{where}: {w}x{h}, custom emoji must be 100x100")
    if rule == "lottie512" and (w, h) != (512, 512):
        errs.append(f"{where}: Lottie canvas {w}x{h}, must be 512x512")
    if rule == "lottie_emoji" and (w, h) not in ((512, 512), (100, 100)):
        errs.append(f"{where}: Lottie canvas {w}x{h}, must be 512x512 or 100x100")
    if max_s and secs is not None and secs > max_s + 0.01:
        errs.append(f"{where}: lasts {secs:.2f} s, over {max_s:.0f} s")
    if max_fps and fps is not None and fps > max_fps + 0.01:
        errs.append(f"{where}: {fps:.2f} fps, over {max_fps}")


def _check_thumb(d, src, names, where, errs):
    t = d.get("thumb")
    if not t:
        return
    if t not in names:
        errs.append(f"{where}: thumb {t} is missing")
        return
    data = src.read(t)
    if hashlib.sha256(data).hexdigest() != d.get("thumb_sha256"):
        errs.append(f"{where}: thumb_sha256 does not match {t}")
    if len(data) > MAX_THUMB:
        errs.append(f"{where}: thumb {t} is {len(data) / KB:.1f} KB, over {MAX_THUMB // KB} KB")
    if sniff_mime(data) not in ("image/webp", "image/jpeg", "image/png"):
        errs.append(f"{where}: thumb {t} is not WebP/JPEG/PNG")
        return
    try:
        w, h = image_size(data)
    except Exception as exc:  # noqa: BLE001
        errs.append(f"{where}: cannot read thumb {t}: {exc}")
        return
    if max(w, h) > MAX_THUMB_SIDE:
        errs.append(f"{where}: thumb {t} is {w}x{h}, over {MAX_THUMB_SIDE}x{MAX_THUMB_SIDE}")


def check_pack(path: str, tmpdir: str | None = None):
    """Checks a pack folder or zip against FORMAT.md. Returns (manifest, errors)."""
    errs: list[str] = []
    tmpdir = tmpdir or os.path.join(os.environ.get("TEMP", "/tmp"), "owpg-packcheck")
    if os.path.isfile(path) and os.path.getsize(path) > MAX_ARCHIVE:
        errs.append(f"archive is over {MAX_ARCHIVE >> 20} MB")
    src = Source(path)
    try:
        names = src.names()
        if MANIFEST not in names:
            return None, [f"{MANIFEST} is not at the root of {path}"]
        raw = src.read(MANIFEST)
        try:
            m = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, [f"parse {MANIFEST}: {exc}"]
        listed = check_manifest(m, errs) or {}
        nameset = set(names)
        for n in names:
            if n == MANIFEST or n in listed:
                continue
            if "/" not in n and EXTRA_ROOT_RE.match(n):
                continue
            errs.append(f"{n} is in the pack but not listed in {MANIFEST}")
        if errs and not isinstance(m, dict):
            return m, errs
        system = m.get("kind") == "system"
        for s in m.get("sets") or []:
            if not isinstance(s, dict):
                continue
            group = "emoji" if s.get("type") == "emoji" else "sticker"
            for ii, it in enumerate(s.get("items") or []):
                if not isinstance(it, dict):
                    continue
                where = f"set {s.get('short_name')} item {ii} ({it.get('name') or it.get('document_id')})"
                f = it.get("file")
                if f not in nameset:
                    errs.append(f"{where}: file {f} is missing")
                    continue
                _check_media(it, src.read(f), where, errs, group, s.get("format"), system, tmpdir)
                _check_thumb(it, src, nameset, where, errs)
        for di, d in enumerate(m.get("documents") or []):
            if not isinstance(d, dict):
                continue
            where = f"documents[{di}] ({d.get('document_id')})"
            f = d.get("file")
            if f not in nameset:
                errs.append(f"{where}: file {f} is missing")
                continue
            _check_media(d, src.read(f), where, errs, None, None, True, tmpdir)
            _check_thumb(d, src, nameset, where, errs)
        return m, errs
    finally:
        src.close()


def compare_versions(old: dict, new: dict, old_raw: bytes, new_raw: bytes):
    """Upgrade rules of FORMAT.md section 7 between two manifests of one pack."""
    errs = []
    if old.get("pack_id") != new.get("pack_id"):
        return errs
    if new.get("version", 0) < old.get("version", 0):
        errs.append(f"version {new.get('version')} is lower than the released {old.get('version')}")
    elif new.get("version") == old.get("version") and old_raw != new_raw:
        errs.append(f"pack.json changed but version is still {new.get('version')}: bump it")

    def docs(m):
        out = {}
        for s in m.get("sets") or []:
            for it in s.get("items") or []:
                out[it.get("document_id")] = it.get("sha256")
        for d in m.get("documents") or []:
            out[d.get("document_id")] = d.get("sha256")
        return out
    od, nd = docs(old), docs(new)
    for did, sha in nd.items():
        if did in od and od[did] != sha:
            errs.append(f"document {did} changed its file: a changed picture needs a new document_id")
    return errs


# ---------------------------------------------------------------- build

ZIP_TIME = (1980, 1, 1, 0, 0, 0)
STORED_EXT = {".webm", ".tgs", ".webp", ".png", ".jpg", ".jpeg", ".zip"}


def build_zip(folder: str, out_path: str):
    """Writes folder as a deterministic zip: sorted names, fixed times and modes,
    pack.json first, media stored, text deflated. Same input -> same bytes."""
    src = Source(folder)
    names = src.names()
    names.sort(key=lambda n: (n != MANIFEST, n))
    tmp = out_path + ".tmp"
    with zipfile.ZipFile(tmp, "w") as z:
        for n in names:
            info = zipfile.ZipInfo(n, date_time=ZIP_TIME)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            ext = os.path.splitext(n)[1].lower()
            info.compress_type = zipfile.ZIP_STORED if ext in STORED_EXT else zipfile.ZIP_DEFLATED
            z.writestr(info, src.read(n), compresslevel=9 if info.compress_type == zipfile.ZIP_DEFLATED else None)
    os.replace(tmp, out_path)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump_manifest(m: dict) -> bytes:
    """Canonical pack.json bytes: 2-space indent, UTF-8 (emoji unescaped), LF, final newline."""
    return (json.dumps(m, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

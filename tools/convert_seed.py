"""One-time converter: owpengram-server data/sticker-seed -> packs (FORMAT.md v1).

    python -I tools/convert_seed.py --seed <owpengram-server>/data/sticker-seed \
        --server <owpengram-server> --stickers <owpengram-stickerpacks> \
        --emoji <owpengram-emojipacks> --system <owpengram-systempacks>

Writes packs/<pack_id>/ folders, copying every file byte for byte, so the
packs carry exactly the files, ids and access hashes the public server already
has (the importer adopts those rows instead of uploading anything).

  owpengram_emoji_export/BasicEmoji_*       -> emojipacks   owpengram-classic-emoji
  owpengram_stickers_export/BasicStickers_* -> stickerpacks owpengram-classic-stickers
  owpengram_stickers_export/BasicAnimals_*  -> stickerpacks owpengram-animals
  telegram_default_stickers_export/*, telegram_emoji_export/*,
  telegram_effects_export, telegram_reactions_export -> systempacks telegram-system

Existing packs/<pack_id>/ folders are replaced.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import packlib  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

THUMB_MARK = re.compile(r"_thumb\d+_")
DIGITS = re.compile(r"(\d{6,})")
THUMB_M = re.compile(r"PhotoSize_typem")

DEFAULT_DIR_KEYS = {
    "DefaultSet_AnimatedEmoji": "animated_emoji",
    "DefaultSet_AnimatedEmojiAnimations": "animated_emoji_animations",
    "DefaultSet_EmojiGenericAnimations": "emoji_generic_animations",
    "DefaultSet_EmojiDefaultStatuses": "emoji_default_statuses",
    "DefaultSet_EmojiDefaultTopicIcons": "emoji_default_topic_icons",
    "DefaultSet_PremiumGifts": "premium_gifts",
    "DefaultSet_TonGifts": "ton_gifts",
    "DefaultSet_Dice_Normal": "dice:\U0001f3b2",
    "DefaultSet_Dice_Dart": "dice:\U0001f3af",
    "DefaultSet_Dice_Basketball": "dice:\U0001f3c0",
    "DefaultSet_Dice_Football": "dice:\u26bd",
    "DefaultSet_Dice_Bowling": "dice:\U0001f3b3",
    "DefaultSet_Dice_Casino": "dice:\U0001f3b0",
}
INPUT_TYPE_KEYS = {
    "InputStickerSetAnimatedEmoji": "animated_emoji",
    "InputStickerSetAnimatedEmojiAnimations": "animated_emoji_animations",
    "InputStickerSetEmojiGenericAnimations": "emoji_generic_animations",
    "InputStickerSetEmojiDefaultStatuses": "emoji_default_statuses",
    "InputStickerSetEmojiChannelDefaultStatuses": "emoji_default_statuses",
    "InputStickerSetEmojiDefaultTopicIcons": "emoji_default_topic_icons",
    "InputStickerSetPremiumGifts": "premium_gifts",
    "InputStickerSetTonGifts": "ton_gifts",
}
EXT = {"video/webm": ".webm", "application/x-tgsticker": ".tgs", "image/webp": ".webp", "image/png": ".png",
       "image/jpeg": ".jpg"}
ATTR_FIELDS = ("w", "h", "alt", "mask", "duration", "round_message", "supports_streaming", "nosound",
               "video_codec", "voice", "title", "performer", "file_name", "free", "text_color")

FLUENT_NOTE = ("Made from Microsoft Fluent Emoji (MIT License, Copyright (c) Microsoft Corporation). "
               "Not affiliated with or endorsed by Microsoft.")

OWN = {
    "BasicEmoji": dict(repo="emoji", pack_id="owpengram-classic-emoji", name="Classic Emoji",
                       description="68 animated custom emoji (faces, hands, hearts, party), free for everyone.",
                       homepage="https://github.com/owpengram/owpengram-emojipacks", featured_order=100),
    "BasicAnimals": dict(repo="stickers", pack_id="owpengram-animals", name="Animals",
                         description="30 animated animal stickers with a white outline and English search keywords.",
                         homepage="https://github.com/owpengram/owpengram-stickerpacks", featured_order=100),
    "BasicStickers": dict(repo="stickers", pack_id="owpengram-classic-stickers", name="Classic Stickers",
                          description="30 animated everyday stickers (greetings, reactions, hearts) with a white outline.",
                          homepage="https://github.com/owpengram/owpengram-stickerpacks", featured_order=200),
}


def die(msg):
    print("[ERROR]", msg)
    sys.exit(1)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "item"


def scan(dir_):
    """Like the server's scanSeedDir: doc id -> main file, doc id -> 'm' thumb file."""
    main, thumb = {}, {}
    if not os.path.isdir(dir_):
        return main, thumb
    for name in os.listdir(dir_):
        full = os.path.join(dir_, name)
        if not os.path.isfile(full):
            continue
        ext = os.path.splitext(name)[1].lower()
        mk = THUMB_MARK.search(name)
        if mk:
            if ext in (".jpg", ".jpeg") and THUMB_M.search(name):
                ids = DIGITS.findall(name[:mk.start()])
                if ids:
                    thumb[int(ids[-1])] = full
            continue
        if ext in (".svg", ".json"):
            continue
        ids = DIGITS.findall(os.path.splitext(name)[0])
        if ids:
            main[int(ids[-1])] = full
    return main, thumb


def norm_attrs(attrs, mime, data):
    out = []
    for a in attrs or []:
        o = {"_": a["_"]}
        for k in ATTR_FIELDS:
            v = a.get(k)
            if v not in (None, False, "", 0, 0.0):
                o[k] = v
        ss = a.get("stickerset")
        if ss and ss.get("id"):
            o["stickerset"] = {"id": ss["id"], "access_hash": ss.get("access_hash", 0)}
        out.append(o)
    if mime == "application/x-tgsticker":
        if not any(a["_"] == "DocumentAttributeSticker" for a in out):
            out.append({"_": "DocumentAttributeSticker"})  # old withSeedStickerAttribute
        if not any(a["_"] == "DocumentAttributeImageSize" for a in out):
            w, h, _, _ = packlib.lottie_info(data)  # old withSeedTGSImageSize
            out.append({"_": "DocumentAttributeImageSize", "w": w, "h": h})
    return out


def inline_thumbs(thumbs):
    out = []
    for t in thumbs or []:
        if t.get("_") in ("PhotoPathSize", "PhotoStrippedSize", "PhotoCachedSize") and t.get("bytes"):
            o = {"_": t["_"], "type": t.get("type", "")}
            if t["_"] == "PhotoCachedSize":
                o["w"], o["h"] = t.get("w", 0), t.get("h", 0)
            o["bytes"] = t["bytes"].lower()
            out.append(o)
    return out


def dims(mime, data, attrs):
    for a in attrs or []:
        if a.get("_") in ("DocumentAttributeImageSize", "DocumentAttributeVideo") and a.get("w"):
            return a["w"], a["h"]
    if mime == "application/x-tgsticker":
        w, h, _, _ = packlib.lottie_info(data)
        return w, h
    return packlib.image_size(data)


class Writer:
    def __init__(self, folder):
        self.folder = folder
        if os.path.isdir(folder):
            shutil.rmtree(folder)
        os.makedirs(folder)
        self.used = set()

    def put(self, rel, data):
        if rel in self.used:
            die(f"two files at {rel}")
        self.used.add(rel)
        p = os.path.join(self.folder, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(data)

    def put_from(self, rel, src):
        with open(src, "rb") as fh:
            data = fh.read()
        self.put(rel, data)
        return data


def read_json(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def packs_by_doc(result):
    packs = result["set"].get("packs") or result.get("packs") or []
    em = {}
    for pk in packs:
        for did in pk["documents"]:
            if did > 0:
                em.setdefault(did, []).append(pk["emoticon"])
    return packs, em


def check_packs_roundtrip(packs, items, where):
    rebuilt = {}
    for it in items:
        for e in it["emoji"]:
            rebuilt.setdefault(e, []).append(it["document_id"])
    orig = [(p["emoticon"], [d for d in p["documents"] if d > 0]) for p in packs]
    if orig != list(rebuilt.items()):
        die(f"{where}: packs cannot be rebuilt from item emoji lists in the same order")


def keywords_by_doc(result):
    out = {}
    for kw in result.get("keywords") or []:
        words = []
        for w in kw.get("keyword") or []:
            w = w.strip().lower()
            if w and w not in words:
                words.append(w)
        if words:
            out.setdefault(kw["document_id"], [])
            out[kw["document_id"]] += [w for w in words if w not in out[kw["document_id"]]]
    return out


# ---------------------------------------------------------------- own packs

def convert_own(seed, short, setdir, repo_root, license_src, spec=None):
    """One own set (a set_info.json export dir) -> packs/<pack_id>/ of repo_root.

    spec: pack_id, name, description, homepage, featured_order (default OWN[short]).
    The version is 1 for a new pack; when the folder already holds the pack, it
    stays the same if nothing changed and goes up by one otherwise."""
    spec = spec or OWN[short]
    info = read_json(os.path.join(setdir, "set_info.json"))
    r = info["result"]
    s = r["set"]
    folder = os.path.join(repo_root, "packs", spec["pack_id"])
    old_raw = None
    if os.path.isfile(os.path.join(folder, "pack.json")):
        with open(os.path.join(folder, "pack.json"), "rb") as fh:
            old_raw = fh.read()
    with open(license_src, "rb") as fh:
        lic = fh.read()
    w = Writer(folder)
    w.put("LICENSE-fluent-emoji.txt", lic)
    main, thumb = scan(os.path.join(setdir, "stickers"))
    packs, em = packs_by_doc(r)
    kws = keywords_by_doc(r)
    is_emoji = bool(s.get("emojis"))
    items, frees, colors, names = [], set(), set(), set()
    for d in r["documents"]:
        did = d["id"]
        meta = d.get("_owpengram") or {}
        base = slug(meta.get("fluent_name") or str(did))
        if base in names:
            base = f"{base}-{did}"
        names.add(base)
        if did not in main:
            die(f"{short}: no file for document {did}")
        data = w.put_from(f"{short}/{base}{EXT[d['mime_type']]}", main[did])
        if len(data) != d["size"]:
            die(f"{short}: document {did} size {d['size']} but file has {len(data)}")
        attrs = d["attributes"]
        vid = next(a for a in attrs if a["_"] == "DocumentAttributeVideo")
        emo = next(a for a in attrs if a["_"] in ("DocumentAttributeSticker", "DocumentAttributeCustomEmoji"))
        if emo.get("stickerset", {}).get("id") != s["id"]:
            die(f"{short}: document {did} points at another set")
        if is_emoji:
            frees.add(bool(emo.get("free")))
            colors.add(bool(emo.get("text_color")))
        it = {
            "document_id": did,
            "access_hash": d["access_hash"],
            "name": meta.get("label") or meta.get("fluent_name") or "",
            "file": f"{short}/{base}{EXT[d['mime_type']]}",
            "sha256": sha(data),
            "size": len(data),
            "mime": d["mime_type"],
            "width": vid["w"],
            "height": vid["h"],
            "duration": vid["duration"],
            "emoji": em.get(did) or die(f"{short}: document {did} is in no pack"),
        }
        if emo.get("alt") and emo["alt"] != it["emoji"][0]:
            it["alt"] = emo["alt"]
        if kws.get(did):
            it["keywords"] = kws[did][:20]
        if did in thumb:
            tdata = open(thumb[did], "rb").read()
            ext = EXT.get(packlib.sniff_mime(tdata)) or die(f"{short}: thumb of {did} is not an image")
            w.put(f"{short}/{base}.thumb{ext}", tdata)
            it["thumb"], it["thumb_sha256"] = f"{short}/{base}.thumb{ext}", sha(tdata)
        if d.get("date"):
            it["date"] = d["date"]
        if not it["name"]:
            del it["name"]
        items.append(it)
    check_packs_roundtrip(packs, items, short)
    st = {
        "id": s["id"],
        "access_hash": s["access_hash"],
        "short_name": s["short_name"],
        "title": s["title"],
        "type": "emoji" if is_emoji else ("masks" if s.get("masks") else "stickers"),
        "format": "video" if s.get("videos") else "animated",
        "official": bool(s.get("official")),
    }
    if is_emoji:
        if len(frees) != 1 or len(colors) != 1:
            die(f"{short}: free/text_color differ between items")
        st["free"], st["text_color"] = frees.pop(), colors.pop()
    st.update({"featured": True, "featured_order": spec["featured_order"], "installed_by_default": False})
    if s.get("thumb_document_id"):
        st["thumb_document_id"] = s["thumb_document_id"]
    st["items"] = items
    m = {
        "format": packlib.FORMAT_VERSION,
        "pack_id": spec["pack_id"],
        "kind": "emoji" if is_emoji else "stickers",
        "name": spec["name"],
        "version": json.loads(old_raw)["version"] if old_raw else 1,
        "author": "OwpenGram",
        "description": spec["description"],
        "license": "MIT",
        "license_note": FLUENT_NOTE,
        "homepage": spec["homepage"],
        "sets": [st],
    }
    raw = packlib.dump_manifest(m)
    if old_raw is not None and raw != old_raw:
        m["version"] += 1
        raw = packlib.dump_manifest(m)
    w.put("pack.json", raw)
    print(f"{spec['pack_id']} v{m['version']}: {len(items)} items -> {folder}")


# ---------------------------------------------------------------- system pack

def system_doc(d, srcdir_main, srcdir_thumb, w, rel_dir, bundled_previews, item_fields=None):
    did = d["id"]
    if did not in srcdir_main:
        return None
    mime = d["mime_type"]
    rel = f"{rel_dir}/{did}{EXT[mime]}"
    data = w.put_from(rel, srcdir_main[did])
    if packlib.sniff_mime(data) != mime:
        die(f"document {did}: file is {packlib.sniff_mime(data)}, export says {mime}")
    attrs = norm_attrs(d.get("attributes"), mime, data)
    wd, ht = dims(mime, data, attrs)
    o = {"document_id": did, "access_hash": d["access_hash"], "file": rel, "sha256": sha(data),
         "size": len(data), "mime": mime, "width": wd, "height": ht}
    if mime == "video/webm":
        o["duration"] = next(a["duration"] for a in attrs if a["_"] == "DocumentAttributeVideo")
    if item_fields:
        o.update(item_fields)
    tsrc = bundled_previews.get(did) or srcdir_thumb.get(did)
    if tsrc:
        tdata = open(tsrc, "rb").read()
        ext = EXT.get(packlib.sniff_mime(tdata)) or die(f"thumb of {did} is not an image")
        trel = f"{rel_dir}/{did}.thumb{ext}"
        w.put(trel, tdata)
        o["thumb"], o["thumb_sha256"] = trel, sha(tdata)
    if d.get("date"):
        o["date"] = d["date"]
    o["attributes"] = attrs
    it = inline_thumbs(d.get("thumbs"))
    if it:
        o["inline_thumbs"] = it
    if d.get("file_reference"):
        o["file_reference"] = d["file_reference"].lower()
    return o


def convert_system(seed, server, repo_root):
    folder = os.path.join(repo_root, "packs", "telegram-system")
    w = Writer(folder)
    previews = {int(os.path.splitext(os.path.basename(p))[0]): p
                for p in glob.glob(os.path.join(server, "internal", "app", "files", "statuspack_previews", "*.png"))}
    sets, set_ids, doc_sha, item_by_id = [], {}, {}, {}
    dirs = []
    dd = os.path.join(seed, "telegram_default_stickers_export")
    for name in sorted(os.listdir(dd)):
        if os.path.isdir(os.path.join(dd, name)):
            dirs.append((name, os.path.join(dd, name), DEFAULT_DIR_KEYS.get(name, "")))
    for cat in sorted(glob.glob(os.path.join(seed, "telegram_*_export"))):
        base = os.path.basename(cat)
        if base == "telegram_default_stickers_export" or not (base.endswith("_emoji_export") or base.endswith("_stickers_export")):
            continue
        for name in sorted(os.listdir(cat)):
            if os.path.isdir(os.path.join(cat, name)):
                dirs.append((name, os.path.join(cat, name), ""))
    for name, setdir, key in dirs:
        info = read_json(os.path.join(setdir, "set_info.json"))
        r = info["result"]
        s = r["set"]
        # Topics is exported in two catalogs, identical but for the file_reference
        # values; the old seed imported the first one (the second had the same set
        # hash and was skipped), so the first wins here too.
        fp = json.dumps({**r, "documents": [{k: v for k, v in d.items() if k != "file_reference"}
                                            for d in r["documents"]]}, sort_keys=True)
        if s["id"] in set_ids:
            if set_ids[s["id"]] != fp:
                die(f"set {s['id']} exported twice with different content")
            continue
        set_ids[s["id"]] = fp
        if not key:
            t = (info.get("input_set_type") or "").lstrip("*").replace("tg.", "")
            key = INPUT_TYPE_KEYS.get(t, "")
        if not key:
            die(f"{name}: no system_key")
        short = s["short_name"]
        main, thumb = scan(os.path.join(setdir, "stickers"))
        packs, em = packs_by_doc(r)
        kws = keywords_by_doc(r)
        items = []
        for d in r["documents"]:
            fields = {"emoji": em.get(d["id"]) or die(f"{short}: document {d['id']} in no pack")}
            if kws.get(d["id"]):
                fields["keywords"] = kws[d["id"]][:20]
            o = system_doc(d, main, thumb, w, short, previews, fields)
            if o is None:
                die(f"{short}: no file for document {d['id']}")
            # emoji/keywords after the media fields, raw fields last
            items.append(o)
            doc_sha[d["id"]] = o["sha256"]
            item_by_id[d["id"]] = o
        check_packs_roundtrip(packs, items, short)
        mimes = {i["mime"] for i in items}
        fmt = "video" if mimes == {"video/webm"} else "animated" if mimes == {"application/x-tgsticker"} else "static"
        st = {"id": s["id"], "access_hash": s["access_hash"], "short_name": short, "title": s["title"],
              "type": "emoji" if s.get("emojis") else ("masks" if s.get("masks") else "stickers"),
              "format": fmt, "official": bool(s.get("official")), "system_key": key}
        if s.get("thumb_document_id"):
            st["thumb_document_id"] = s["thumb_document_id"]
        st["items"] = items
        sets.append(st)
        print(f"  {key:28} {short:24} {len(items)} items")

    documents, loose = [], set()
    replaced_thumbs = []

    def w_read(rel):
        with open(os.path.join(w.folder, *rel.split("/")), "rb") as fh:
            return fh.read()

    def w_remove(rel):
        os.remove(os.path.join(w.folder, *rel.split("/")))
        w.used.discard(rel)
    # effects
    ed = os.path.join(seed, "telegram_effects_export")
    eff = read_json(os.path.join(ed, "effects.json"))["result"]
    emain, ethumb = scan(os.path.join(ed, "documents"))
    edocs = {d["id"]: d for d in eff["documents"]}

    def use(did, src_main, src_thumb, src_docs, rel_dir):
        if not did or did not in src_docs:
            return None
        if did in doc_sha:  # already a set item (animated emoji): keep the set's copy
            data = open(src_main[did], "rb").read() if did in src_main else None
            if data is not None and sha(data) != doc_sha[did]:
                die(f"document {did}: effect copy differs from the set copy")
            # The old seed imported such a document twice and kept the better of the
            # two 'm' thumbs (mergeSeedDocumentThumbs: same 128x128 size, so the
            # bigger file): keep that one.
            it = item_by_id.get(did)
            if it is not None and did in src_thumb:
                tdata = open(src_thumb[did], "rb").read()
                cur = len(w_read(it["thumb"])) if "thumb" in it else -1
                if len(tdata) > cur:
                    ext = EXT.get(packlib.sniff_mime(tdata)) or die(f"thumb of {did} is not an image")
                    if "thumb" in it:
                        w_remove(it["thumb"])
                    trel = it["file"].rsplit(".", 1)[0] + ".thumb" + ext
                    w.put(trel, tdata)
                    it["thumb"], it["thumb_sha256"] = trel, sha(tdata)
                    replaced_thumbs.append(did)
            return did
        if did not in loose:
            o = system_doc(src_docs[did], src_main, src_thumb, w, rel_dir, {})
            if o is None:
                return None
            documents.append(o)
            loose.add(did)
            doc_sha[did] = o["sha256"]
        return did

    effects = []
    for e in eff["effects"]:
        if not e.get("id") or not e.get("effect_sticker_id"):
            continue
        st = use(e["effect_sticker_id"], emain, ethumb, edocs, "documents")
        if not st:
            continue
        o = {"id": e["id"], "emoticon": e["emoticon"]}
        si = use(e.get("static_icon_id"), emain, ethumb, edocs, "documents")
        if si:
            o["static_icon"] = si
        o["effect_sticker"] = st
        ea = use(e.get("effect_animation_id"), emain, ethumb, edocs, "documents")
        if ea:
            o["effect_animation"] = ea
        o["premium_required"] = bool(e.get("premium_required"))
        effects.append(o)
    # reactions
    rd = os.path.join(seed, "telegram_reactions_export")
    rr = read_json(os.path.join(rd, "global_json", "available_reactions_raw.json"))["result"]["reactions"]
    rmain, rthumb = scan(os.path.join(rd, "reactions"))
    reactions = []
    fields = ("static_icon", "appear_animation", "select_animation", "activate_animation",
              "effect_animation", "around_animation", "center_icon")
    for x in rr:
        o = {"reaction": x["reaction"], "title": x.get("title", ""), "inactive": bool(x.get("inactive")),
             "premium": bool(x.get("premium"))}
        for f in fields:
            d = x.get(f)
            if d and d.get("id"):
                got = use(d["id"], rmain, rthumb, {d["id"]: d}, "documents")
                if got:
                    o[f] = got
        reactions.append(o)
    m = {
        "format": packlib.FORMAT_VERSION,
        "pack_id": "telegram-system",
        "kind": "system",
        "name": "Telegram system sets",
        "version": 1,
        "author": "Telegram (exported assets)",
        "description": "Animated emoji, dice, gift stickers, generic animations, default status and topic "
                       "icon sets, available reactions and message effects, as exported from Telegram. "
                       "LOCAL ONLY: never publish.",
        "license": "proprietary",
        "license_note": "Telegram's own assets. Not covered by any licence we hold; do not redistribute.",
        "sets": sets,
        "documents": documents,
        "reactions": reactions,
        "effects": effects,
    }
    w.put("pack.json", packlib.dump_manifest(m))
    print(f"  {len(replaced_thumbs)} set items got the bigger thumb of their effects copy")
    print(f"telegram-system: {len(sets)} sets, {len(documents)} loose documents, {len(reactions)} reactions, "
          f"{len(effects)} effects -> {folder}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--server", required=True)
    ap.add_argument("--stickers")
    ap.add_argument("--emoji")
    ap.add_argument("--system")
    a = ap.parse_args()
    lic = os.path.join(a.seed, "owpengram_emoji_export", "LICENSE-fluent-emoji.txt")
    for cat in ("owpengram_emoji_export", "owpengram_stickers_export"):
        for d in sorted(glob.glob(os.path.join(a.seed, cat, "*_*"))):
            if not os.path.isdir(d):
                continue
            short = os.path.basename(d).rsplit("_", 1)[0]
            if short not in OWN:
                die(f"unknown own set {short}")
            repo = a.emoji if OWN[short]["repo"] == "emoji" else a.stickers
            if repo:
                convert_own(a.seed, short, d, repo, lic)
    if a.system:
        convert_system(a.seed, a.server, a.system)


if __name__ == "__main__":
    main()

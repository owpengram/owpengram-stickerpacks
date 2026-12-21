# OwpenGram sticker and emoji pack format

`format_version` **1** (2026-12-21). The same text is in `owpengram-stickerpacks`
and `owpengram-emojipacks`; keep both copies identical. `tools/packlib.py` in
either repo is the reference checker for this text.

A **pack** is what a server admin installs: one `.zip` that adds one or more
sticker sets (stickers or custom emoji) to a server, or, for the system pack,
the sets, reactions and message effects the clients expect to exist. It follows
the same ideas as the GIF packs and gift packs: a `pack.json` manifest at the
root plus the files it lists, versioned, imported with upgrade in place, never
deleting a document anyone may still hold.

## 1. Archive layout

```
owpengram-animals-v1.zip
├── pack.json                     the manifest (this document)
├── LICENSE.txt                   optional: licence / attribution texts
├── BasicAnimals/                 one folder per set, named after its short_name
│   ├── cat-with-tears-of-joy.webm
│   ├── cat-with-tears-of-joy.thumb.webp
│   └── ...
└── documents/                    system pack only: documents outside any set
```

* `pack.json` must be at the root of the zip (not in a sub-folder).
* Every file a manifest lists must be in the archive, and every file in the
  archive must be listed, except text files at the root whose name starts with
  `LICENSE`, `ATTRIBUTION`, `NOTICE` or `README` (`.txt` / `.md`), which are
  copied along for the admin and ignored by the server.
* Paths in the manifest are relative, use `/`, no `..`, no `\`, no `:`, and are
  case-sensitive. The folder names above are a convention, not a rule.
* The archive is at most **512 MB**; zip entries are stored or deflated, no
  encryption, no symlinks.
* The release asset name is `<pack_id>-v<version>.zip`.

## 2. pack.json

```json
{
  "format": 1,
  "pack_id": "owpengram-animals",
  "kind": "stickers",
  "name": "Animals",
  "version": 1,
  "author": "OwpenGram",
  "description": "30 animated animal stickers.",
  "license": "MIT",
  "license_note": "Made from Microsoft Fluent Emoji (MIT, Copyright (c) Microsoft Corporation). Not endorsed by Microsoft.",
  "homepage": "https://github.com/owpengram/owpengram-stickerpacks",
  "sets": [ { "...": "see 3" } ]
}
```

| Field | Rule |
|---|---|
| `format` | `1`. A server refuses a format it does not know. |
| `pack_id` | 1-64 chars `a-z 0-9 - _`, starts with a letter or digit. The pack's identity on every server: never change it, never reuse it for another pack. |
| `kind` | `stickers` (every set is a sticker or mask set), `emoji` (every set is a custom emoji set) or `system` (Telegram system sets, reactions, effects; see 6). |
| `name` | 1-64 bytes, shown in the admin panel. |
| `version` | Integer >= 1. Bump it for **every** change, however small (see 7). |
| `author`, `description`, `homepage` | Optional, admin panel only. `description` <= 512 bytes. |
| `license` | Required: an SPDX id (`MIT`, `CC-BY-4.0`, ...) or `proprietary`. |
| `license_note` | Optional, <= 1024 bytes: attribution the admin must keep. |
| `sets` | 1-200 sets (a `system` pack may also have 0 sets). |
| `documents`, `reactions`, `effects` | `system` packs only (see 6). |

Unknown fields are rejected everywhere (a typo must not silently drop data).

**One set per pack** for our own sticker and emoji packs, so an admin installs
and removes sets one by one. A pack may hold several sets (a themed bundle);
the system pack holds all system sets.

## 3. Sets

```json
{
  "id": 1279555253068482821,
  "access_hash": -3793751805060948150,
  "short_name": "BasicAnimals",
  "title": "Animals",
  "type": "stickers",
  "format": "video",
  "official": true,
  "featured": true,
  "featured_order": 100,
  "thumb_document_id": 4325618064904712718,
  "items": [ { "...": "see 4" } ]
}
```

| Field | Rule |
|---|---|
| `id` | Set id, int64 > 0, unique on the server. **Pinned**: the importer creates the set with exactly this id, so every server (and the public server's existing rows) has the same id. |
| `access_hash` | int64, pinned like `id`. |
| `short_name` | 5-32 chars, `A-Z a-z 0-9 _`, starts with a letter, no `__`, does not end with `_`; unique case-insensitively among the pack's sets. This is the `t.me/addstickers/<short_name>` / `addemoji` name. |
| `title` | 1-64 bytes. |
| `type` | `stickers`, `masks` or `emoji`. Must match the pack `kind` (`stickers` packs: `stickers`/`masks`; `emoji` packs: `emoji`); `system` packs: any. |
| `format` | `video` (all items WebM), `animated` (all items TGS) or `static` (all items WebP/PNG). One format per set, like Telegram. |
| `official` | Optional, default `false`. `true` = shown as an official set (our own sets are). |
| `free` | `emoji` sets only, optional, default `true`: custom emoji usable without Premium (`documentAttributeCustomEmoji.free`). |
| `text_color` | `emoji` sets only, optional, default `false`: the emoji is tinted with the text colour (`text_color`). |
| `featured` | Optional, default `false`: the set is offered in Trending (`messages.getFeaturedStickers` / `getFeaturedEmojiStickers`). |
| `featured_order` | Optional int, default `1000`: lower comes first in Trending; ties by `short_name`. Ours: Classic Emoji `100`; Animals `100`, Classic Stickers `200`. |
| `installed_by_default` | Optional, default `false`: install the set for every new account (none of ours do). |
| `thumb_document_id` | Optional: the `document_id` of one of the set's items, used as the set thumbnail. Default: the first item. |
| `system_key` | `system` packs only (see 6); empty / absent otherwise. |
| `items` | 1-120 items (`emoji` sets: 1-200; sets with a `system_key`: 1-2000, AnimatedEmoji has 598), in the set's order. |

The **set hash** clients use to refetch a set (`stickerSet.hash`) is not in the
pack: the importer computes it from the set's content, so any change to a
title, order, emoji, keyword or file changes it (see 8.4).

## 4. Items (stickers, custom emoji)

```json
{
  "document_id": 4335264020208670517,
  "access_hash": 2604225193891514269,
  "name": "laughing cat",
  "file": "BasicAnimals/cat-with-tears-of-joy.webm",
  "sha256": "64 lowercase hex chars",
  "size": 88640,
  "mime": "video/webm",
  "width": 512,
  "height": 512,
  "duration": 2.042,
  "emoji": ["😹", "😂", "🐱"],
  "keywords": ["cat", "kitty", "laugh", "lol"],
  "thumb": "BasicAnimals/cat-with-tears-of-joy.thumb.webp",
  "thumb_sha256": "64 lowercase hex chars",
  "date": "2026-12-21T00:00:00Z"
}
```

| Field | Rule |
|---|---|
| `document_id` | int64 > 0, **pinned** document id. Unique within the pack. A document id is bound to its content forever: a changed picture gets a **new** `document_id` (clients cache documents by id), the old one simply leaves the set. |
| `access_hash` | int64, pinned. |
| `name` | Optional, <= 128 bytes: a human label (admin panel, previews). Not sent to clients. |
| `file` | The sticker file in the archive. |
| `sha256` | sha256 of `file`, lowercase hex; checked on import. Two items of a set may not share content (sets with a `system_key` excepted: Telegram's AnimatedEmoji and EmojiAnimations repeat some files under different document ids). |
| `size` | Byte size of `file`; checked on import. |
| `mime` | `video/webm` (format `video`), `application/x-tgsticker` (format `animated`), `image/webp` or `image/png` (format `static`). |
| `width`, `height` | Pixel size (TGS: the Lottie `w`/`h`). See the limits in 5. |
| `duration` | Seconds, `video` only, > 0. |
| `emoji` | 1-20 emoji the item is listed under, in order. They become the set's `packs` (emoticon -> documents) and the emoji search. |
| `alt` | Optional: the alt text (`documentAttributeSticker.alt` / `documentAttributeCustomEmoji.alt`). Default `emoji[0]`. |
| `keywords` | Optional, 0-20 search keywords, each 1-32 chars, lower case (`stickerKeyword`). |
| `thumb` | Optional raster preview, the document's `m` thumb: WebP, JPEG or PNG, at most 128x128 and 32 KB, so the server inlines it (`PhotoCachedSize`, served as a downloadable `photoSize`). Strongly recommended for `video` and `animated` items: panels show it until the file loads. |
| `thumb_sha256` | Required with `thumb`. |
| `date` | Optional RFC 3339 document date; default: the import time. Our packs pin it so imports are reproducible. |
| `mask_coords` | `masks` sets only, optional: `{"n":0..3,"x":float,"y":float,"zoom":float}`. |

The importer derives the document attributes from these fields:

* `video`: `documentAttributeVideo{w,h,duration,nosound}` + filename `sticker.webm`;
* `animated`: `documentAttributeImageSize{w,h}` + filename `AnimatedSticker.tgs`;
* `static`: `documentAttributeImageSize{w,h}` + filename `sticker.webp` / `sticker.png`;
* plus `documentAttributeSticker{alt, stickerset}` (types `stickers`/`masks`,
  `mask` and `mask_coords` for masks) or
  `documentAttributeCustomEmoji{alt, free, text_color, stickerset}` (type
  `emoji`), the `stickerset` being the set's own `id`/`access_hash`.

## 5. File limits (the checker enforces them, the importer must too)

These are Telegram's own limits (core.telegram.org/stickers), the same the
server's `stickers.*` methods apply (`internal/domain/sticker_editor.go`). A
file over a limit fails the whole pack.

| Set type | Format | File | Size | Pixels | Other |
|---|---|---|---|---|---|
| stickers / masks | video | WebM VP9, no audio | <= 256 KB | one side 512, the other <= 512 | <= 3 s, <= 30 fps |
| stickers / masks | animated | TGS (gzip Lottie) | <= 64 KB | Lottie 512x512 | <= 3 s, <= 60 fps |
| stickers / masks | static | WebP or PNG | <= 512 KB | one side 512, the other <= 512 | |
| emoji | video | WebM VP9, no audio | <= 64 KB | 100x100 | <= 3 s, <= 30 fps |
| emoji | animated | TGS | <= 64 KB | Lottie 512x512 (or 100x100) | <= 3 s, <= 60 fps |
| emoji | static | WebP or PNG | <= 128 KB | 100x100 | |
| any | `thumb` | WebP / JPEG / PNG | <= 32 KB | <= 128x128 | |

(1 KB = 1024 bytes.) The emoji video limit is ours: Telegram accepts 256 KB,
but 64 KB keeps the emoji panel light and every file of Classic Emoji is
under it. The **system pack** is exempt from the pixel, duration and fps rules
(Telegram's own assets: dice, effects and animated emoji animations are
longer or larger canvases), but not from the byte limits; its loose
`documents` are capped at 512 KB each.

## 6. The system pack (`kind: "system"`)

Holds what clients ask for by constructor rather than by name: the animated
emoji set, dice, the premium/TON gift stickers, generic animations, the
default status and topic icon sets, the available reactions and the message
effects. Exactly one `system` pack is imported on a server; a second one with
another `pack_id` is refused.

### 6.1 System sets

A set with `system_key` is served for that constructor:

| `system_key` | Served for |
|---|---|
| `animated_emoji` | `inputStickerSetAnimatedEmoji` |
| `animated_emoji_animations` | `inputStickerSetAnimatedEmojiAnimations` |
| `emoji_generic_animations` | `inputStickerSetEmojiGenericAnimations` |
| `dice:<emoji>` | `inputStickerSetDice{emoticon}` (🎲 🎯 🏀 ⚽ 🎳 🎰) |
| `premium_gifts` | `inputStickerSetPremiumGifts` |
| `ton_gifts` | `inputStickerSetTonGifts` |
| `emoji_default_statuses` | `inputStickerSetEmojiDefaultStatuses` and `inputStickerSetEmojiChannelDefaultStatuses` |
| `emoji_default_topic_icons` | `inputStickerSetEmojiDefaultTopicIcons` |

(the values of `domain.StickerSetSystemKey*` and of the old seed's
`systemKeyForDefaultSet` / `systemKeyForInputSetType`). A `system_key` is
unique in the pack. System sets are never featured.

### 6.2 Raw document fields (system pack only)

Telegram's exported documents carry details our derived attributes would
lose (PhotoPathSize outlines, a `documentAttributeSticker` pointing at another
set, effect icons with no attributes at all). To migrate them losslessly an
item or a loose document of a `system` pack may carry:

| Field | Meaning |
|---|---|
| `attributes` | The document attributes, verbatim, in the old seed JSON shape (`{"_":"DocumentAttributeImageSize","w":512,"h":512}`, `DocumentAttributeSticker` / `CustomEmoji` with `alt`, `stickerset{id,access_hash}`, `mask`, `free`, `text_color`, `DocumentAttributeVideo`, `DocumentAttributeAnimated`, `DocumentAttributeFilename`). When present the importer uses them **instead of** deriving them (section 4). |
| `inline_thumbs` | Non-downloadable thumbs, verbatim: `PhotoPathSize` / `PhotoStrippedSize` / `PhotoCachedSize` with `type` and hex `bytes` (and `w`,`h` for cached). The raster `m` thumb is always the `thumb` file. |
| `file_reference` | Hex file reference as exported (may be empty). |

`width`/`height` stay required for TGS and WebP documents (they are in the
`DocumentAttributeImageSize`); `duration` for WebM.

The system pack's raw `attributes` already contain the repairs the old seed
made at import time (`withSeedStickerAttribute`: a bare
`DocumentAttributeSticker` on every TGS that lacked one; `withSeedTGSImageSize`:
`DocumentAttributeImageSize` from the Lottie `w`/`h`), so the importer can use
them as they are. An empty list (`"attributes": []`, the reactions' static
WebP icons) means "no attributes", not "derive them".

### 6.3 Loose documents, reactions, effects

```json
"documents": [
  { "document_id": 900000000004, "access_hash": 1, "file": "documents/900000000004.tgs",
    "sha256": "...", "size": 12345, "mime": "application/x-tgsticker",
    "width": 512, "height": 512, "thumb": "documents/900000000004.thumb.jpg", "thumb_sha256": "...",
    "attributes": [{"_": "DocumentAttributeAnimated"}], "date": "..." }
],
"reactions": [
  { "reaction": "👍", "title": "Thumbs Up", "inactive": false, "premium": false,
    "static_icon": 900000000001, "appear_animation": 900000000002, "select_animation": 900000000003,
    "activate_animation": 900000000004, "effect_animation": 900000000005,
    "around_animation": 900000000006, "center_icon": 900000000007 }
],
"effects": [
  { "id": 5107584321108051014, "emoticon": "👍", "static_icon": 4988077362902991652,
    "effect_sticker": 5181593617004757506, "effect_animation": 5107584321108051014,
    "premium_required": false }
]
```

* `documents`: documents that are not items of a set, same fields as an item
  without `emoji` / `alt` / `keywords`. A document id is listed once in the
  whole pack (set items and loose documents together).
* `reactions`: `messages.getAvailableReactions`, in order. Every `*_icon` /
  `*_animation` is a `document_id` of the pack (item or loose document);
  `static_icon`, `appear_animation`, `select_animation`, `activate_animation`,
  `effect_animation` are required, `around_animation` and `center_icon`
  optional.
* `effects`: `messages.getAvailableEffects`, in order. `id` is the effect id
  (int64 > 0, unique); `effect_sticker` is required; `static_icon` and
  `effect_animation` optional; all are `document_id`s of the pack. An effect
  may point at an item of a set (several effect stickers are animated emoji).

## 7. Versions and upgrades

The server records, per installed pack, `pack_id`, `version` and the sha256 of
the `pack.json` bytes.

| The server gets | It does |
|---|---|
| the installed version, same `pack.json` | Nothing (one read). Missing blobs (storage eviction) are restored. |
| the installed version, different `pack.json` | Refused: "pack content changed without a version bump". |
| a newer version | Upgrade in place (below). |
| an older version | Refused (upload) / ignored (folder scan). |

An upgrade, per set (matched by set `id`):

* **new set**: created with the pinned ids;
* **set still in the pack**: updated in place: title, short_name, flags,
  order, thumb, featured hints and the item list are replaced by the pack's;
  users who installed or archived it keep it installed / archived (it is the
  same set id); the hash changes, so clients refetch it;
* **item removed** from a set: leaves the set; its document stays (messages,
  favourites and recents that hold it keep working; the storage retention
  sweep decides about it later, as for every document);
* **item whose picture changed**: must come with a new `document_id` (rule in
  4); the importer refuses a known `document_id` with a different `sha256`;
* **set removed** from the pack: the set is soft-deleted (like the admin
  panel's Delete set): it leaves Trending, search and users' installed lists;
  its documents stay;
* **renamed** title or short_name: the set keeps its id; the old short_name
  link stops working (Telegram behaves the same).

**Removing a pack** in the admin panel soft-deletes all its sets (documents
stay) and drops its version record; removing the system pack is refused while
it is the only provider of a `system_key`, or needs an explicit confirmation
(dice, animated emoji and reactions stop working).

## 8. Notes for the importer (owpengram-server)

1. **Adopting the existing rows.** The public server already has these sets
   and documents from the old `data/sticker-seed` mechanism with exactly the
   pinned ids in our packs (the packs were converted from that seed byte for
   byte). Match sets by `id` and documents by `document_id`; a match whose
   stored blob sha256 equals the item's `sha256` is adopted without uploading
   anything. Then the set row gets its `pack_id`, and its hash is recomputed
   (one refetch per client, harmless).
2. **Safety of pinned ids.** Refuse the pack (as a whole, naming the item) when
   a pinned set `id` exists as a set created by a user or bot (`creator` != 0),
   or a pinned `document_id` exists with different content (sha256 or size).
   A pinned `short_name` taken by another live set: skip that set with a
   warning, like the old seed did, and report it in the dry run.
3. **Same document in two places.** In the system pack a document id appears
   once; effects reference set items by id. The old seed imported 240
   documents twice: 120 AnimatedEmoji items (effect stickers) and 120
   EmojiAnimations items (effect animations) were also in `effects.json`. The
   effects' copy ran last and overwrote the attributes with a `stickerset`
   reference carrying another access_hash (AnimatedEmoji 8183401502352715040
   instead of the set's 2402979518494590727, EmojiAnimations
   -6512269136921585419 instead of 7364168738895014282), and the two `m`
   thumbs were merged (the bigger file won). The system pack keeps the set's
   attributes (correct access_hash, PhotoPathSize outline) and the thumb the
   old merge kept (169 items carry the effects' thumb). So adopting those 240
   documents must **update their attributes in place** even though their
   blobs are unchanged. In general: on adoption the document metadata
   (attributes, thumbs, date) always comes from the pack.
4. **Set hash.** Suggested: `int32` from the first 4 bytes (big endian) of the
   sha256 of the set's raw JSON bytes as they appear in `pack.json`
   (`json.RawMessage`). It changes whenever anything in the set changes and is
   reproducible on every server.
5. **Kind mapping.** `type` `stickers`/`masks`/`emoji` -> `StickerSetKindStickers`
   / `Masks` / `Emoji`; a set with `system_key` -> `StickerSetKindSystem`.
   `format` `video` -> `Videos=true`; `animated` -> `Animated=true`; `static` ->
   neither. `official` -> `Official`. `featured` / `featured_order` replace the
   old `SortOrder` (own sets were `-1000 + n`); `installed_by_default` replaces
   `seedStickerSetInstalled` (always false today).
6. **Thumbs.** `thumb` is the `m` raster preview: inline it as
   `PhotoCachedSize` (<= 32 KB, guaranteed by the format) and write the
   `doc:<id>:m` blob, as `seedRasterFallbackThumb` + `ensureSeedCachedThumbBlobs`
   do today. The 11 Status Pack documents have no thumb in the export; their
   first-frame PNG previews (`statuspack_previews/*.png`, embedded in the
   server) are now the `thumb` of those items, so the embedded copies can go.
7. **IDs in JSON.** ids are JSON numbers up to 2^63-1. Parse them as int64 in
   Go (not float64), and send them to the admin UI as strings: JavaScript
   numbers lose precision above 2^53.
8. **Mapping from the old `set_info.json`** (what the converter did, so the
   migration is lossless):

   | old seed | pack |
   |---|---|
   | `result.set.id`, `access_hash`, `title`, `short_name`, `official`, `masks`, `emojis` | set `id`, `access_hash`, `title`, `short_name`, `official`, `type` |
   | `result.set.videos` / `.tgs` files | set `format` |
   | `result.set.hash`, `count` | dropped (computed) |
   | `result.set.thumb_document_id` | `thumb_document_id` |
   | `input_set_type`, dir name `DefaultSet_*` | `system_key` |
   | `result.packs[]` (emoticon -> documents) | item `emoji` lists, in document order (rebuilding `packs` from them gives back the exact original order for all 17 existing sets) |
   | attribute `alt` | item `alt` when it differs from `emoji[0]` |
   | `result.keywords[]` | item `keywords` |
   | `documents[].id`, `access_hash`, `date`, `mime_type`, `size` | item `document_id`, `access_hash`, `date`, `mime`, `size` |
   | `DocumentAttributeVideo` w/h/duration, `ImageSize` w/h | item `width`, `height`, `duration` |
   | `DocumentAttributeCustomEmoji.free/text_color` | set `free` / `text_color` (own packs) or raw `attributes` (system pack) |
   | `<id>.<ext>` file | item `file` + `sha256` |
   | `<id>_thumb1_PhotoSize_typem_128x128.jpg` | item `thumb` (named by its real content type: our own sets' "jpg" thumbs are WebP bytes) |
   | `thumbs[]` PhotoPathSize etc. | `inline_thumbs` (system pack) |
   | `_owpengram.fluent_name` / `label` | item `name` |
   | `telegram_reactions_export`, `telegram_effects_export` | system pack `reactions`, `effects`, `documents` |

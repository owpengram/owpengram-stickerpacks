# Attribution

The pictures in `packs/` are derived from **Microsoft Fluent Emoji**:

- animated: https://github.com/microsoft/fluentui-emoji-animated
- static 3D: https://github.com/microsoft/fluentui-emoji

Both are released under the MIT License, Copyright (c) Microsoft Corporation
(full text in [LICENSE](LICENSE); a copy, `LICENSE-fluent-emoji.txt`, is inside
every pack and every release zip). The MIT licence allows using, modifying and
redistributing them, also commercially, provided the copyright and permission
notice are kept with every copy.

What we changed: frames resized to the Telegram sticker / custom emoji canvas
(512 px stickers with a white die-cut outline, 100 px emoji), re-timed to at
most 3 s, encoded as WebM VP9 with alpha; three static images got a generated
pulse animation. Generator: `media/own-stickers/scripts/fluent_sets.py` in the
OwpenGram project.

The sets are not affiliated with, sponsored or endorsed by Microsoft; the
names "Microsoft" and "Fluent" are not used for the sets. When you show the
sets in an app's licences screen, credit "Microsoft Fluent Emoji (MIT)".

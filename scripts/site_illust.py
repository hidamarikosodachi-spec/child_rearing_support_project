#!/usr/bin/env python3
"""自前サイトの挿絵を作る（Gemini・横長 16:9 → 1200x675 の JPEG）。

    .venv/bin/python scripts/site_illust.py <名前> "<絵の指示>" [<名前> "<指示>" ...]

出力は web/kosodachi/img/<名前>.jpg。既にあるものは作り直さない（--force で作り直す）。
絵に文字は入れない。人物の顔は参照画像にそろえる。子どもは必ず服を着せる。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemini_image import generate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web/kosodachi/img"
REF = ROOT / "assets/reels/manga_douga/src_2.png"
STYLE = ("やわらかい水彩と色えんぴつの、日本の絵本のような挿絵。あたたかいクリーム色と淡いオレンジの光。"
         "横長の構図。絵の中に文字・吹き出し・ロゴは入れない。子どもは必ず服をきちんと着ている。"
         "人物は日本の親子で、参照画像と同じやさしい絵柄にそろえる。")


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--force"]
    force = "--force" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    for name, prompt in zip(args[0::2], args[1::2]):
        dst = OUT / f"{name}.jpg"
        if dst.exists() and not force:
            print(f"  あり: {dst.name}")
            continue
        im = generate(f"{prompt}\n{STYLE}", [REF], aspect="16:9").convert("RGB")
        w, h = im.size
        th = round(w * 9 / 16)
        if th < h:
            t = (h - th) // 2
            im = im.crop((0, t, w, t + th))
        im = im.resize((1200, 675))
        im.save(dst, "JPEG", quality=82, optimize=True, progressive=True)
        print(f"  → {dst.name} {dst.stat().st_size // 1024}KB")


if __name__ == "__main__":
    main()

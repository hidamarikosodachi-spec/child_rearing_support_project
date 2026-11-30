#!/usr/bin/env python3
"""公開済み（または下書き）note 記事の**見出し画像だけ**を差し替える。

`note_article_draft.py` は新規下書きのときしか見出し画像を入れない。題を付け替えたあとに
画像の文字を合わせるために使う（2026-11-30 型 v2 への書き直し）。

    LD_LIBRARY_PATH=... .venv/bin/python scripts/note_eyecatch_update.py <article.md> [...] [--commit]

- 画像は assets/thumbnails/<slug>.png、key は front-matter の note_draft_key。
- `--commit` 無しは dry-run（対象を表示するだけ）。
- 差し替え後に API を再取得し、eyecatch の URL が変わったことを確かめる（「送れた」と「反映された」は別）。
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from note_article_draft import AUTH, UA  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def meta(md: Path) -> tuple[str | None, Path]:
    s = md.read_text(encoding="utf-8")
    k = re.search(r"(?m)^note_draft_key:\s*(n[0-9a-f]{12})", s)
    slug = re.search(r"(?m)^slug:\s*(\S+)", s)
    name = slug.group(1) if slug else md.stem
    return (k.group(1) if k else None), ROOT / "assets/thumbnails" / f"{name}.png"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("articles", nargs="+", type=Path)
    ap.add_argument("--commit", action="store_true")
    a = ap.parse_args()
    jobs = []
    for md in a.articles:
        key, img = meta(md)
        if not key or not img.exists():
            print(f"skip {md.name}: key={key} img={img.exists()}")
            continue
        jobs.append((md, key, img))
        print(f"→ {md.name}  {key}  {img.name}")
    if not a.commit:
        print(f"[DRY-RUN] {len(jobs)} 件。差し替えていません。")
        return

    from playwright.sync_api import sync_playwright

    ok = 0
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(storage_state=str(AUTH), user_agent=UA)
        try:
            for md, key, img in jobs:
                d = ctx.request.get(f"https://note.com/api/v3/notes/{key}").json()["data"]
                before = d.get("eyecatch")
                r = ctx.request.post(
                    "https://note.com/api/v1/image_upload/note_eyecatch",
                    headers={"X-Requested-With": "XMLHttpRequest", "Referer": f"https://editor.note.com/notes/{key}/edit/"},
                    multipart={"note_id": str(d["id"]), "width": "1920", "height": "1006",
                               "file": {"name": img.name, "mimeType": "image/png", "buffer": img.read_bytes()}},
                )
                time.sleep(3)
                after = ctx.request.get(f"https://note.com/api/v3/notes/{key}").json()["data"].get("eyecatch")
                changed = bool(after) and after != before
                ok += changed
                print(f"   [{'OK' if changed else '未反映'}] {md.name} http={r.status} {after if changed else r.text()[:200]}")
                time.sleep(4)
        finally:
            ctx.storage_state(path=str(AUTH))
            b.close()
    print(f"完了: {ok}/{len(jobs)} 件（API で反映を確認）")


if __name__ == "__main__":
    main()

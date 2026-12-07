#!/usr/bin/env python3
"""SNS から note へ移った人数を数える（read-only）。

なぜ必要か:
  note の統計では流入元が分からない。SNS に貼るリンクを
  `https://hidamari-kosodachi.com/go/<noteキー>?s=<経由元>` にしておくと、
  `web/functions/go/[key].js` が D1 の `clicks` に1行記録して note へ転送する。
  2026-10-18 に仕組みは入れたが、**集計を一度も読んでいなかった**（2026-12-08 に気づいた）。

    .venv/bin/python scripts/note_clicks.py            # 直近14日
    .venv/bin/python scripts/note_clicks.py --days 7

経由元: ig（プロフィールのリンク → /note/ 一覧）／threads（告知の返信に付けたリンク）
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent.parent
DB = "hidamari-matcher"


def _q(sql: str) -> list[dict]:
    env = os.environ.copy()
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("CLOUDFLARE_") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    r = subprocess.run(["npx", "--yes", "wrangler", "d1", "execute", DB, "--remote", "--json", "--command", sql],
                       cwd=ROOT / "web", env=env, capture_output=True, text=True, timeout=300)
    m = re.search(r"\[\s*\{.*\}\s*\]", r.stdout, re.S)
    if not m:
        sys.exit(f"D1 から取得できませんでした:\n{r.stdout[-400:]}\n{r.stderr[-400:]}")
    return json.loads(m.group(0))[0]["results"]


@click.command(help="SNS → note のクリック数（経由元別・記事別）。")
@click.option("--days", default=14, show_default=True)
def main(days: int) -> None:
    total = _q("SELECT COALESCE(src,'-') src, COUNT(*) n, MIN(created_at) first, MAX(created_at) last "
               "FROM clicks GROUP BY src ORDER BY n DESC")
    click.echo("=== 累計（経由元別）===")
    if not total:
        click.echo("  0 件（まだ誰も押していない）")
    for r in total:
        click.echo(f"  {r['src']:<10} {r['n']:>4}  初回 {r['first'][:10]}  最後 {r['last'][:10]}")
    rows = _q("SELECT date(created_at,'+9 hours') d, COALESCE(src,'-') src, note_key, COUNT(*) n FROM clicks "
              f"WHERE created_at >= datetime('now','-{int(days)} days') GROUP BY d, src, note_key ORDER BY d DESC, n DESC")
    click.echo(f"\n=== 直近{days}日（日・経由元・記事）===")
    if not rows:
        click.echo("  0 件")
    for r in rows:
        click.echo(f"  {r['d']}  {r['src']:<10} {r['note_key']}  {r['n']}")


if __name__ == "__main__":
    main()

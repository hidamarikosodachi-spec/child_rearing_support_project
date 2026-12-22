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
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent.parent
DB = "hidamari-matcher"
AUTO_SEC = 120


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


def _post_times() -> list[datetime]:
    """Threads に投稿した時刻（UTC）。投稿の瞬間に Threads 側がリンク先を取りに来るので、それを人と数えないために使う。"""
    out = []
    log = ROOT / "docs/posted_log/threads.jsonl"
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                t = json.loads(line).get("posted_at")
                if t:
                    out.append(datetime.fromisoformat(t).astimezone(timezone.utc).replace(tzinfo=None))
            except (ValueError, json.JSONDecodeError):
                continue
    return out


@click.command(help="SNS → note のクリック数（経由元別・記事別）。")
@click.option("--days", default=14, show_default=True)
def main(days: int) -> None:
    # 2026-12-22：Threads 経由 16件のうち 15件が「投稿した時刻の数秒以内」だった＝Threads 側の自動取得で、人ではない。
    # UA の bot 判定をすり抜けるので、投稿時刻の前後 AUTO_SEC 秒は「投稿時の自動取得」として分けて数える。
    posts = _post_times()
    raw = _q("SELECT created_at, COALESCE(src,'-') src, note_key FROM clicks ORDER BY created_at")
    for r in raw:
        t = datetime.fromisoformat(r["created_at"])
        r["auto"] = r["src"] == "threads" and any(abs((t - p).total_seconds()) <= AUTO_SEC for p in posts)
        r["d"] = (t + timedelta(hours=9)).strftime("%Y-%m-%d")
    click.echo(f"=== 累計（経由元別・人と思われる数／投稿時の自動取得＝投稿の前後{AUTO_SEC}秒）===")
    if not raw:
        click.echo("  0 件（まだ誰も押していない）")
    for src in sorted({r["src"] for r in raw}):
        rs = [r for r in raw if r["src"] == src]
        auto = sum(r["auto"] for r in rs)
        click.echo(f"  {src:<10} 人 {len(rs) - auto:>3}  自動 {auto:>3}  初回 {rs[0]['d']}  最後 {rs[-1]['d']}")
    since = (datetime.now(timezone.utc) + timedelta(hours=9) - timedelta(days=days)).strftime("%Y-%m-%d")
    click.echo(f"\n=== 直近{days}日（日・経由元・記事・人／自動）===")
    agg: dict[tuple, list[int]] = {}
    for r in raw:
        if r["d"] >= since:
            a = agg.setdefault((r["d"], r["src"], r["note_key"]), [0, 0])
            a[1 if r["auto"] else 0] += 1
    if not agg:
        click.echo("  0 件")
    for (d, src, key), (human, auto) in sorted(agg.items(), reverse=True):
        click.echo(f"  {d}  {src:<10} {key}  人 {human}  自動 {auto}")


if __name__ == "__main__":
    main()

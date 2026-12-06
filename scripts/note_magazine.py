"""note のマガジンに、公開済みの記事を入れる（2026-12-06・F-5）。

  list                      自分のマガジンと記事数を表示（read-only）
  add --magazine KEY <article.md>... [--commit]
                            記事（front-matter の published_url）をマガジンに入れる。
                            --commit 無しは dry-run。

- API: POST /api/v3/magazines/{magazine_key}/notes {"note_key": "..."}（x-requested-with 必須）。
- すでに入っている記事は 4xx が返るので、失敗として表示して次へ進む。
- 1件ごとに2秒あける。反映は、実行の前後でマガジンの記事数を比べて確かめる。
- マガジンの key は docs/note/profile_v1.md に記録。
"""
from __future__ import annotations

import re
import time
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth/note_state.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
HEAD = {"x-requested-with": "XMLHttpRequest"}


def _ctx(p):
    b = p.chromium.launch(headless=True)
    return b, b.new_context(storage_state=str(STATE), user_agent=UA, locale="ja-JP")


def _get(ctx, url: str):
    last = None
    for i in range(4):
        try:
            return ctx.request.get(url, headers=HEAD).json()
        except Exception as e:  # noqa: BLE001  接続切れに備える
            last = e
            time.sleep(2 + i * 2)
    raise last  # type: ignore[misc]


def _magazines(ctx, note_key: str) -> list[dict]:
    return _get(ctx, f"https://note.com/api/v3/magazines/add_to_magazines?note_key={note_key}")["data"]["magazines"]


def _key_of(path: Path) -> tuple[str, str]:
    fm = path.read_text(encoding="utf-8").split("---", 2)[1]
    if not re.search(r"^status: published", fm, re.M):
        raise click.ClickException(f"未公開の記事です: {path.name}")
    m = re.search(r"^published_url: \S*/(n[0-9a-f]+)", fm, re.M)
    if not m:
        raise click.ClickException(f"published_url がありません: {path.name}")
    t = re.search(r'^title: "?(.+?)"?$', fm, re.M)
    return m.group(1), (t.group(1) if t else path.name)


@click.group()
def cli() -> None:
    pass


@cli.command("list")
def list_cmd() -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx = _ctx(p)
        for m in _magazines(ctx, "ne295c0b0009e"):
            click.echo(f"{m['key']}  {m['note_count']:>3}本  {'非公開' if m.get('is_private') else '公開'}  {m['name']}")
        b.close()


@cli.command()
@click.option("--magazine", required=True, help="マガジンの key（m で始まる）")
@click.argument("articles", nargs=-1, type=click.Path(exists=True, path_type=Path))
@click.option("--commit", is_flag=True)
def add(magazine: str, articles: tuple[Path, ...], commit: bool) -> None:
    items = [_key_of(a) for a in articles]
    for k, t in items:
        click.echo(f"  → {k}  {t[:40]}")
    if not commit:
        click.echo(f"\n[DRY-RUN] {len(items)} 本。実際には入れていません。")
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx = _ctx(p)
        before = {m["key"]: m["note_count"] for m in _magazines(ctx, items[0][0])}.get(magazine)
        if before is None:
            raise click.ClickException(f"自分のマガジンに {magazine} がありません")
        ok = 0
        for k, t in items:
            try:
                r = ctx.request.post(f"https://note.com/api/v3/magazines/{magazine}/notes",
                                     data={"note_key": k}, headers=HEAD)
                if r.status in (200, 201):
                    ok += 1
                else:
                    click.echo(f"   [FAIL {r.status}] {k} {t[:30]} {r.text()[:120]}")
            except Exception as e:  # noqa: BLE001
                click.echo(f"   [FAIL] {k} {t[:30]} {e}")
            time.sleep(2)
        after = {m["key"]: m["note_count"] for m in _magazines(ctx, items[0][0])}.get(magazine)
        click.echo(f"\n完了: 送信成功 {ok}/{len(items)} 本／マガジンの記事数 {before} → {after}")
        b.close()


if __name__ == "__main__":
    cli()

"""note フォロー（ガードレール付き・dry-run 既定）。F-1（monetization_strategy_v1・オーナー GO 2026-11-29）。

方針:
  - **1日5人まで**。記事を読んでスキを付けた相手だけをフォローする。
  - 対象は CEO が1件ずつ選んだリスト（docs/drafts/note_follows/YYYY-MM-DD.json）。自動選定で流さない。
  - 全操作を .auth/note_follow_log.jsonl に記録。kill-switch は接触コメントと共用（.auth/STOP_COMMENTS）。
  - `--commit` 無しは dry-run（ブラウザも開かない）。
  - 反映は API（creators の isFollowing）で確かめる。「押せた」と「反映された」は別。

使い方:
  note_follow.py candidates            # 候補を出す（read-only）
  note_follow.py candidates --magazine madbd3e2cc8fe   # マガジンに載っている書き手から出す（2026-12-29）
  note_follow.py run --date YYYY-MM-DD [--commit]
  note_follow.py status                # フォロー返し率（read-only）

ドラフト形式: [{"urlname": "...", "url": "<読んだ記事のURL>", "like": true, "approved": true, "why": "..."}]
"""
from __future__ import annotations

import json
import random
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import click

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AUTH_PATH = PROJECT_ROOT / ".auth" / "note_state.json"
LOG_PATH = PROJECT_ROOT / ".auth" / "note_follow_log.jsonl"
STOP_FILE = PROJECT_ROOT / ".auth" / "STOP_COMMENTS"
DRAFTS_DIR = PROJECT_ROOT / "docs" / "drafts" / "note_follows"
MY_URLNAME = "hidamari_sodachi"
DAILY_MAX = 5
MIN_GAP_SEC, MAX_GAP_SEC = 60, 150
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
TAGS = ["子育て", "育児", "育児日記", "子育て記録", "イヤイヤ期", "2歳", "3歳", "保育園"]


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _cookie() -> str:
    st = json.loads(AUTH_PATH.read_text(encoding="utf-8"))
    return "; ".join(f"{c['name']}={c['value']}" for c in st["cookies"] if "note.com" in c["domain"])


def _get(url: str) -> Any:
    # 接続が切られる日がある（2026-12-03）。反映確認の取得失敗で「フォローしたのに未記録」に
    # なったため、4回まで試す。
    import time
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Cookie": _cookie()})
    last: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError:
            raise
        except OSError as e:
            last = e
            time.sleep(2 + attempt * 2)
    raise last  # type: ignore[misc]


def _creator(urlname: str) -> dict[str, Any]:
    return _get(f"https://note.com/api/v2/creators/{urlname}")["data"]


def _logs() -> list[dict[str, Any]]:
    if not LOG_PATH.exists():
        return []
    out = []
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:  # noqa: BLE001
            continue
    return out


def _log(rec: dict[str, Any]) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now(timezone.utc).astimezone().isoformat(), "date": _today(), **rec}
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _followed_names() -> set[str]:
    return {r["urlname"] for r in _logs() if r.get("action") == "follow" and r.get("verified")}


@click.group()
def cli() -> None:
    pass


@cli.command(help="フォロー候補を出す（read-only）。")
@click.option("--limit", default=20)
@click.option("--magazine", default=None, help="マガジンの key。タグの代わりに、そのマガジンの書き手から出す。")
@click.option("--pages", default=3, help="マガジンを何ページ読むか（1ページ100本）。")
def candidates(limit: int, magazine: str | None, pages: int) -> None:
    done = _followed_names()
    seen: set[str] = set()
    rows = []
    if magazine:
        sources = [(f"magazine p{p}", f"https://note.com/api/v1/magazines/{magazine}/notes?page={p}")
                   for p in range(1, pages + 1)]
    else:
        sources = [(t, "https://note.com/api/v3/hashtags/" + urllib.parse.quote(t) + "/notes?page=1") for t in TAGS]
    # マガジンからは、500人以上をフォローしている大量フォロー型を外す（読者にならない・12/26 の数え）。
    fg_max = 499 if magazine else 5000
    for tag, src in sources:
        try:
            data = _get(src)
        except Exception as exc:  # noqa: BLE001
            click.echo(f"[warn] {tag}: {exc}", err=True)
            continue
        for n in data.get("data", {}).get("notes", []):
            u = (n.get("user") or {}).get("urlname")
            if not u or u in seen or u in done or u == MY_URLNAME or n.get("price"):
                continue
            seen.add(u)
            try:
                c = _creator(u)
            except Exception:  # noqa: BLE001
                continue
            fw, fg = c.get("followerCount") or 0, c.get("followingCount") or 0
            # 小さめで、自分からもフォローする書き手（フォロー返しが起きやすい）。業者・大手は外す。
            if c.get("isFollowing") or not (10 <= fw <= 1500) or fg < fw * 0.4 or fg > fg_max:
                continue
            rows.append((u, c.get("nickname"), fw, fg, c.get("isFollowed"), n.get("name"),
                         f"https://note.com/{u}/n/{n.get('key')}", (n.get("body") or "")[:70]))
            if len(rows) >= limit:
                break
            time.sleep(0.4)
        if len(rows) >= limit:
            break
    for u, nick, fw, fg, back, title, url, body in rows:
        click.echo(f"@{u}（{nick}） FW{fw}/フォロー中{fg}{' ★既にフォローされている' if back else ''}\n"
                   f"   {title}\n   {url}\n   {body}\n")


@cli.command(help="ドラフトの相手をフォローする（--commit 無しは dry-run）。")
@click.option("--date", required=True)
@click.option("--commit", is_flag=True)
def run(date: str, commit: bool) -> None:
    if STOP_FILE.exists():
        raise click.ClickException("kill-switch（.auth/STOP_COMMENTS）があるため停止。")
    path = DRAFTS_DIR / f"{date}.json"
    if not path.exists():
        raise click.ClickException(f"ドラフトがありません: {path}")
    drafts = [d for d in json.loads(path.read_text(encoding="utf-8")) if d.get("approved")]
    today_n = sum(1 for r in _logs() if r.get("date") == _today() and r.get("action") == "follow" and r.get("verified"))
    done = _followed_names()
    queue = []
    for d in drafts:
        if d["urlname"] in done:
            click.echo(f"  skip（フォロー済）@{d['urlname']}")
            continue
        if today_n + len(queue) >= DAILY_MAX:
            click.echo(f"  ⛔ 1日{DAILY_MAX}人の上限。@{d['urlname']} は見送り")
            continue
        queue.append(d)
    for d in queue:
        click.echo(f"  → @{d['urlname']}  {d.get('url')}  like={d.get('like', True)}")
    if not commit:
        click.echo(f"\n[DRY-RUN] {len(queue)} 人。実際のフォローはしていません。")
        return

    from playwright.sync_api import sync_playwright

    ok = 0
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(storage_state=str(AUTH_PATH), viewport={"width": 1280, "height": 1000}, user_agent=UA)
        page = ctx.new_page()
        for i, d in enumerate(queue, 1):
            if STOP_FILE.exists():
                click.echo("kill-switch 検出。中断します。")
                break
            u = d["urlname"]
            try:
                page.goto(d["url"], wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4000)
                # 読む時間を置く（記事を下まで送る）
                for _ in range(6):
                    page.mouse.wheel(0, 900)
                    page.wait_for_timeout(random.randint(1500, 3500))
                liked = False
                if d.get("like", True):
                    try:
                        page.keyboard.press("Escape")  # 読み込み時に出るモーダルがスキを遮る（2026-11-29）
                        page.wait_for_timeout(800)
                        page.locator("button:has(svg[aria-label='スキ']), button[aria-label='スキ']").first.click(timeout=8000)
                        page.wait_for_timeout(2500)
                        page.keyboard.press("Escape")
                        liked = True
                    except Exception as exc:  # noqa: BLE001
                        click.echo(f"   [warn] スキ失敗: {exc}", err=True)
                # フォロー（記事ページのボタン → 無ければプロフィール）
                btn = page.get_by_role("button", name="フォロー", exact=True).first
                if btn.count() == 0:
                    page.goto(f"https://note.com/{u}", wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(4000)
                    btn = page.get_by_role("button", name="フォロー", exact=True).first
                btn.scroll_into_view_if_needed(timeout=8000)
                btn.click(timeout=8000)
                page.wait_for_timeout(4000)
                verified = bool(_creator(u).get("isFollowing"))
                _log({"action": "follow", "urlname": u, "url": d["url"], "liked": liked, "ok": True, "verified": verified})
                click.echo(f"   [{'OK' if verified else '未反映'}] @{u} フォロー{'＋スキ' if liked else ''}")
                ok += verified
            except Exception as exc:  # noqa: BLE001
                _log({"action": "follow", "urlname": u, "url": d.get("url"), "ok": False, "verified": False, "error": str(exc)[:300]})
                click.echo(f"   [FAIL] @{u}: {exc}", err=True)
            if i < len(queue):
                gap = random.uniform(MIN_GAP_SEC, MAX_GAP_SEC)
                click.echo(f"   …次まで {int(gap)} 秒待機")
                time.sleep(gap)
        b.close()
    click.echo(f"\n完了: {ok}/{len(queue)} 人（API で反映を確認）")


@cli.command(help="フォロー返し率を出す（read-only）。")
def status() -> None:
    names = sorted(_followed_names())
    back = 0
    for u in names:
        try:
            c = _creator(u)
        except Exception:  # noqa: BLE001
            continue
        if c.get("isFollowed"):
            back += 1
        time.sleep(0.3)
    me = _creator(MY_URLNAME)
    rate = f"{back / len(names) * 100:.0f}%" if names else "—"
    click.echo(f"フォローした人 {len(names)} ／ フォロー返し {back}（{rate}）／ 自分のフォロワー {me.get('followerCount')}")


if __name__ == "__main__":
    cli()

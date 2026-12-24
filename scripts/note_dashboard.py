#!/usr/bin/env python3
"""note ダッシュボードの指標（インプレッション・PV・スキ・コメント・フォロワー）を取得する。

背景（2026-09-27）:
  これまで集計していたのは記事別 PV の**累計**だけだった。累計だけ見ると
  「増えていない」に見えるが、note のダッシュボードは**日次のインプレッション**を持っていて、
  そちらは明確に伸びていた（オーナーの指摘で判明）。伸びを見落とさないため、
  ダッシュボードと同じ指標をここで取る。

取得方法:
  note のダッシュボードは GraphQL（POST /api/v3/graphql）。保存済みセッションで
  ブラウザからページを開き、返ってきたレスポンスを拾う（クエリを自前で組まないので UI 変更に強い）。

    .venv/bin/python scripts/note_dashboard.py            # 直近28日
    .venv/bin/python scripts/note_dashboard.py --json
    .venv/bin/python scripts/note_dashboard.py --notes 0  # 記事別を全件（既定は新しい順に20本）

記事別の表示回数（2026-12-24 追加）:
  ダッシュボードの記事一覧（Dashboard_StatPageQuery）は、記事ごとの表示回数・PV・スキを
  直近28日分で返す。日別の合計だけでは「どの記事が表示されたのか」が分からなかった
  （12/22 の山が note 65 だったことを、これで初めて確かめた）。
  「開いた割合」= PV ÷ 表示。表示が多いのに開かれない記事／少ないのによく開かれる記事を見分ける。
  一覧は20本ずつ届くので、ページを下へ送って続きを読み込む。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent.parent
AUTH = ROOT / ".auth/note_state.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
CREATOR = "hidamari_sodachi"
JST = timezone(timedelta(hours=9))


def _jst_date(iso: str) -> str:
    """note の publishedAt（UTC）を日本時間の日付にする。"""
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(JST).strftime("%Y-%m-%d")
    except ValueError:
        return iso[:10]


def fetch() -> dict:
    from playwright.sync_api import sync_playwright

    out: dict = {"summary": None, "chart": [], "followers": None, "notes": []}
    notes: dict = {}
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(storage_state=str(AUTH), user_agent=UA,
                            viewport={"width": 1400, "height": 1000})
        pg = ctx.new_page()

        def on_resp(r):
            if "graphql" not in r.url or r.request.method != "POST":
                return
            try:
                op = json.loads(r.request.post_data or "{}").get("operationName")
                raw = r.text()
            except Exception:  # noqa: BLE001
                return
            # summary は @defer で multipart ストリームとして届くため、JSON として一発で
            # 読めないことがある。生テキストから metrics ブロックを拾う。
            if "dashboardSummary" in raw and "impressionCount" in raw:
                m = re.search(r'"metrics"\s*:\s*\{(.*?)\}', raw, re.S)
                if m:
                    try:
                        out["summary"] = json.loads("{" + m.group(1) + "}")
                    except Exception:  # noqa: BLE001
                        pass
            try:
                body = json.loads(raw)
            except Exception:  # noqa: BLE001
                return
            if not isinstance(body, dict):
                return
            data = body.get("data") or {}
            if op == "Dashboard_MetricChartQuery":
                pts = (data.get("dashboardMetricChart") or {}).get("points") or []
                if pts:
                    out["chart"] = [{"date": x["startDate"], "value": x["value"]} for x in pts]
            for e in ((data.get("dashboardNoteListConnection") or {}).get("edges") or []):
                node = e.get("node") or {}
                n, m = node.get("note") or {}, node.get("metrics") or {}
                if not n.get("key"):
                    continue
                notes[n["key"]] = {
                    "key": n["key"], "title": n.get("title") or "",
                    "published": _jst_date(n.get("publishedAt") or ""),
                    "impressions": m.get("impressionCount") or 0,
                    "pv": m.get("pageViewCount") or 0,
                    "likes": m.get("likeCount") or 0,
                    "comments": m.get("commentCount") or 0,
                }

        pg.on("response", on_resp)
        pg.goto("https://note.com/dashboard", wait_until="networkidle", timeout=60000)
        pg.wait_for_timeout(9000)
        if out["summary"] is None:   # @defer の遅延分を待つ
            pg.wait_for_timeout(6000)
        # 記事一覧の続きを読み込む（20本ずつ）。増えなくなったら止める。
        for _ in range(12):
            before = len(notes)
            pg.mouse.wheel(0, 20000)
            pg.wait_for_timeout(1500)
            for txt in ("もっとみる", "もっと見る"):
                try:
                    el = pg.get_by_text(txt).first
                    if el.is_visible():
                        el.click()
                        pg.wait_for_timeout(2500)
                except Exception:  # noqa: BLE001
                    pass
            if len(notes) == before:
                break
        out["notes"] = sorted(notes.values(), key=lambda x: x["published"], reverse=True)
        r = ctx.request.get(f"https://note.com/api/v2/creators/{CREATOR}")
        out["followers"] = (r.json().get("data") or {}).get("followerCount")
        ctx.storage_state(path=str(AUTH))
        b.close()
    return out


@click.command(help="note ダッシュボードの指標を取得する（読み取り専用）。")
@click.option("--json", "as_json", is_flag=True)
@click.option("--notes", "n_notes", default=20, show_default=True,
              help="記事別に出す本数（新しい順）。0 で全件。")
def main(as_json: bool, n_notes: int) -> None:
    d = fetch()
    if as_json:
        click.echo(json.dumps(d, ensure_ascii=False, indent=2))
        return
    # @defer の途中チャンクを拾うと部分値になることがあるため、
    # インプレッション合計はチャート（日次）の合計を正とする（ダッシュボード表示と一致）。
    total = sum(p["value"] for p in d["chart"])
    click.echo("=== note ダッシュボード（直近28日）===")
    click.echo(f"インプレッション: {total}")
    click.echo(f"フォロワー      : {d.get('followers', '—')} 人")
    pts = [p for p in d["chart"] if p["value"]]
    if pts:
        click.echo("\n--- インプレッションの推移（0 の日は省略）---")
        for p in pts[-14:]:
            click.echo(f"  {p['date']}  {p['value']:>4}  {'█' * min(40, p['value'] // 2)}")
        head = sum(p["value"] for p in d["chart"][-7:])
        prev = sum(p["value"] for p in d["chart"][-14:-7])
        click.echo(f"\n直近7日 {head} ／ その前7日 {prev} → {'+' if head >= prev else ''}{head - prev}")
    rows = d.get("notes") or []
    if rows:
        # 28日より前に公開した記事は、表示の一部しか入らない。中央値はこの期間に公開した記事だけで取る。
        start = d["chart"][0]["date"] if d.get("chart") else ""
        imps = sorted(r["impressions"] for r in rows if r["published"] >= start) or \
            sorted(r["impressions"] for r in rows)
        med = imps[len(imps) // 2]
        shown = rows if n_notes <= 0 else rows[:n_notes]
        click.echo(f"\n--- 記事別（直近28日分・新しい順・{len(shown)}/{len(rows)}本）---")
        click.echo(f"この期間に公開した記事の表示の中央値 {med}。★ は中央値の2倍以上。開いた割合 = PV ÷ 表示。")
        click.echo("  公開日        表示    PV  開いた割合  スキ  題")
        for r in shown:
            rate = f"{r['pv'] / r['impressions'] * 100:4.1f}%" if r["impressions"] else "   —"
            star = "★" if med and r["impressions"] >= med * 2 else "  "
            click.echo(f"  {r['published']} {star}{r['impressions']:>5} {r['pv']:>5}   {rate:>6}   {r['likes']:>3}  {r['title'][:26]}")
    else:
        click.echo("\n（記事別の数字は取れませんでした）")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Google Search Console（自前サイト）の検索データを取得する（読み取り専用）。

なぜ必要か:
  Cloudflare Web Analytics は「来た人」しか見えない。検索記事 44本に流入が無いとき、
  **検索に載っていないのか／載っているが表示されないのか／表示されるが押されないのか**
  を切り分けられなかった（2026-12-06）。それが分かるのは Search Console だけ。

    .venv/bin/python scripts/search_console.py                # 直近28日の検索語・ページ
    .venv/bin/python scripts/search_console.py --days 7
    .venv/bin/python scripts/search_console.py --inspect      # 記事ごとに、検索に載っているか
    .venv/bin/python scripts/search_console.py --write        # docs/insights/search_console.md に保存

準備（オーナーが1回だけ・docs/site/search_console_setup.md）:
  サービスアカウントの鍵を `.auth/gsc_service_account.json` に置き、
  そのメールアドレスを Search Console の「ユーザーと権限」に「制限付き」で追加する。
"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

import click

ROOT = Path(__file__).resolve().parent.parent
KEY = ROOT / ".auth" / "gsc_service_account.json"
SITE = "sc-domain:hidamari-kosodachi.com"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
OUT = ROOT / "docs" / "insights" / "search_console.md"


def _session():
    if not KEY.exists():
        raise click.ClickException(
            f"鍵が無い: {KEY}\n準備の手順は docs/site/search_console_setup.md")
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    cred = service_account.Credentials.from_service_account_file(str(KEY), scopes=[SCOPE])
    return AuthorizedSession(cred), cred.service_account_email


def _site() -> str:
    return urllib.parse.quote(SITE, safe="")


def _query(s, start: date, end: date, dims: list[str], limit: int = 250) -> list[dict]:
    r = s.post(
        f"https://www.googleapis.com/webmasters/v3/sites/{_site()}/searchAnalytics/query",
        json={"startDate": start.isoformat(), "endDate": end.isoformat(),
              "dimensions": dims, "rowLimit": limit}, timeout=30)
    if r.status_code == 403:
        raise click.ClickException(
            "403: このサービスアカウントは、Search Console のプロパティに追加されていない。\n"
            "「設定 → ユーザーと権限 → ユーザーを追加」でメールアドレスを追加する。\n" + r.text[:300])
    r.raise_for_status()
    return r.json().get("rows", [])


def _sitemaps(s) -> list[dict]:
    r = s.get(f"https://www.googleapis.com/webmasters/v3/sites/{_site()}/sitemaps", timeout=30)
    r.raise_for_status()
    return r.json().get("sitemap", [])


def _inspect(s, url: str) -> dict:
    r = s.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
               json={"inspectionUrl": url, "siteUrl": SITE, "languageCode": "ja"}, timeout=60)
    r.raise_for_status()
    return r.json().get("inspectionResult", {}).get("indexStatusResult", {})


def _article_urls() -> list[str]:
    xml = (ROOT / "web" / "sitemap.xml").read_text(encoding="utf-8")
    urls = re.findall(r"<loc>([^<]+)</loc>", xml)
    skip = ("/category/", "/tag/", "/kosodachi/all")
    return [u for u in urls if not any(k in u for k in skip)]


def _row(r: dict) -> str:
    return (f"| {r['keys'][0].replace('https://hidamari-kosodachi.com', '')} | "
            f"{int(r['impressions'])} | {int(r['clicks'])} | {r['position']:.1f} |")


@click.command(help="Search Console の検索語・ページ・インデックス状況（read-only）。")
@click.option("--days", default=28, show_default=True, help="さかのぼる日数")
@click.option("--inspect", "do_inspect", is_flag=True, help="記事ごとにインデックス状況を調べる（1件ずつ・遅い）")
@click.option("--write", is_flag=True, help="docs/insights/search_console.md に保存")
def main(days: int, do_inspect: bool, write: bool) -> None:
    s, email = _session()
    # Search Console のデータは2〜3日遅れて入る
    end = date.today() - timedelta(days=2)
    start = end - timedelta(days=days - 1)
    L: list[str] = [
        "---", "tags: [insights, site, search]", "status: generated",
        f"date: {date.today().isoformat()}", "---", "",
        f"# Search Console（{start} 〜 {end}・{days}日）", "",
        "> `scripts/search_console.py --write` が生成する。手で編集しない。", ""]

    daily = _query(s, start, end, ["date"])
    imp = sum(int(r["impressions"]) for r in daily)
    clk = sum(int(r["clicks"]) for r in daily)
    L += [f"- 表示回数 **{imp}** ／ クリック **{clk}**"
          f"（クリック率 {clk / imp * 100:.1f}%）" if imp else "- 表示回数 **0** ／ クリック **0**", ""]

    for sm in _sitemaps(s):
        c = (sm.get("contents") or [{}])[0]
        L.append(f"- sitemap `{sm.get('path')}`：送信 {c.get('submitted', '?')} ページ"
                 f"・最後に読まれた日 {str(sm.get('lastDownloaded', '?'))[:10]}"
                 f"・エラー {sm.get('errors', 0)}・警告 {sm.get('warnings', 0)}")
    L.append("")

    for title, dim in (("検索語（表示回数の多い順）", "query"), ("ページ（表示回数の多い順）", "page")):
        rows = sorted(_query(s, start, end, [dim]), key=lambda r: -r["impressions"])
        L += [f"## {title}", ""]
        if not rows:
            L += ["データなし。", ""]
            continue
        L += [f"| {'検索語' if dim == 'query' else 'ページ'} | 表示 | クリック | 平均順位 |", "|---|---|---|---|"]
        L += [_row(r) for r in rows[:40]]
        L.append("")

    if do_inspect:
        urls = _article_urls()
        L += [f"## インデックス状況（{len(urls)} ページ）", "", "| ページ | 判定 | 状態 | 最後に読まれた日 |", "|---|---|---|---|"]
        ok = 0
        for u in urls:
            try:
                st = _inspect(s, u)
            except Exception as e:  # noqa: BLE001
                L.append(f"| {u.replace('https://hidamari-kosodachi.com', '')} | 取得失敗 | {str(e)[:60]} | |")
                continue
            ok += st.get("verdict") == "PASS"
            L.append(f"| {u.replace('https://hidamari-kosodachi.com', '')} | {st.get('verdict', '?')} | "
                     f"{st.get('coverageState', '?')} | {str(st.get('lastCrawlTime', '—'))[:10]} |")
        L += ["", f"検索に載っている：**{ok} / {len(urls)}**", ""]

    text = "\n".join(L) + "\n"
    click.echo(text)
    if write:
        OUT.write_text(text, encoding="utf-8")
        click.echo(f"→ {OUT.relative_to(ROOT)}（{email}）")


if __name__ == "__main__":
    main()

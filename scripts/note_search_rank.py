"""note 内の検索で、うちの記事が何番目に出るか（read-only・上位100件）。

2026-12-29 の「題に打たれる言葉を入れると順位が動くか」の確認用。読むのは 1/1 と、2本とも圏外のときの 1/5、参考の 1/28 だけ。
使い方: .venv/bin/python scripts/note_search_rank.py [語 ...]
"""
import json
import sys
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
WORDS = ["登園しぶり", "トイトレ", "行きしぶり 保育園", "トイレトレーニング", "赤ちゃん返り", "夜泣き いつまで"]

for q in sys.argv[1:] or WORDS:
    rows = []
    for start in range(0, 100, 20):
        url = f"https://note.com/api/v3/searches?context=note&q={urllib.parse.quote(q)}&size=20&start={start}"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        rows += json.load(urllib.request.urlopen(req, timeout=20))["data"]["notes"]["contents"]
        time.sleep(0.4)
    mine = [(i + 1, n["key"]) for i, n in enumerate(rows) if n["user"]["urlname"] == "hidamari_sodachi"]
    print(f"{q} | 取得 {len(rows)} | うち {mine or '圏外'}")

#!/bin/bash
# 承認済みの記事 md を、新しい note として公開し、API で末尾まで確かめる（2026-12-07）。
#   scripts/note_publish_daily.sh docs/note/articles/<article>.md YYYY-MM-DD
# 手順: 下書き作成 → front-matter を published に → 公開（タグつき）→ API で
#       状態・見出し画像・「今日の子育てヒント」・タグ数・内部メモの漏れ・冒頭と末尾を表示。
# ⚠️ 下書き作成が「確認の取得」だけ落ちることがある。key が出ていれば作り直さない（二重になる）。
# このあとにやること: promote_note_article.py（画像を目で見る）→ デプロイ → ストーリー投稿 →
#       note_magazine.py add でマガジンへ。
set -u
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=$HOME/.local/opt/libs/extracted/usr/lib/x86_64-linux-gnu
F=$1; D=$2
grep -q "^status: ceo_approved" "$F" || { echo "status が ceo_approved ではありません: $F"; exit 1; }
out=$(.venv/bin/python scripts/note_article_draft.py "$F" 2>&1); echo "$out" | grep -E "^key:|^editor:|ECONNRESET" | cut -c1-200
K=$(echo "$out" | grep -o "notes/n[0-9a-f]*" | head -1 | cut -d/ -f2)
[ -z "$K" ] && K=$(echo "$out" | grep -o "^key: n[0-9a-f]*" | cut -d' ' -f2)
[ -z "$K" ] && { echo "NO KEY（下書きが作れていない可能性）"; echo "$out" | tail -5 | cut -c1-300; exit 1; }
echo "KEY=$K"
sed -i "s|^status: ceo_approved.*|status: published\nnote_draft_key: $K\npublished: $D\npublished_url: https://note.com/hidamari_sodachi/n/$K|" "$F"
.venv/bin/python scripts/note_article_update.py "$F" --key "$K" --publish --tags 2>&1 | grep -E "^本文|^status|^hashtags|ECONNRESET" | cut -c1-250
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
J=$(mktemp)
for i in 1 2 3 4 5; do curl -s -m 20 -A "$UA" "https://note.com/api/v3/notes/$K" > "$J"; [ -s "$J" ] && break; sleep 5; done
.venv/bin/python -I - "$J" <<'P'
import json,re,sys
d=json.load(open(sys.argv[1]))['data']; t=re.sub('<[^>]+>','',d.get('body') or '')
print('API:',d['status'],'|',d['name'])
print('eyecatch',bool(d.get('eyecatch')),'hint','今日の子育てヒント' in t,'len',len(t),'tags',len(d.get('hashtag_notes',[])))
bad=re.findall(r'.{0,25}(?:OpenAlex|照合|abstract_only|未照合|二次情報|要確認|CEO|オーナー|本ファイル|下書き|20\d\d-\d\d-\d\d).{0,25}',t)
print('内部メモ:',bad or 'なし'); print('HEAD:',t[:90]); print('TAIL:',t[-330:])
P
rm -f "$J"

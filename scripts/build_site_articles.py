#!/usr/bin/env python3
"""docs/site/articles/*.md → web/kosodachi/<slug>.html を生成する（検索流入用の記事）。

役割の分担（[[writing_voice_web_v1]]）:
  Threads/IG = 物語 ／ note = 連載（理論をとなりに並べる） ／ 自前サイト = 検索から来た人への実用記事

front-matter:
  slug / title / description / search_intent / status(draft|published) / date / theory / related_note

    python3 scripts/build_site_articles.py            # published のみ生成
    python3 scripts/build_site_articles.py --all      # draft も生成（確認用）
"""
from __future__ import annotations

import datetime as _dt

# GitHub Actions のランナーは UTC。朝6時台に走ると UTC ではまだ前日で、
# その日の予約記事が出ない（2026-10-05 に実際に取りこぼした）。日本時間で判定する。
_JST = _dt.timezone(_dt.timedelta(hours=9))


def _today() -> str:
    return _dt.datetime.now(_JST).date().isoformat()

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs/site/articles"
OUT = ROOT / "web/kosodachi"
SITE = "https://hidamari-kosodachi.com"

# カテゴリは増やさない（迷子になる）。詳細は docs/site/taxonomy_v1.md
TAGS = {  # slug: (表示名, 軸)
    "age-0-1": ("0〜1歳", "年齢"), "age-2-3": ("2〜3歳", "年齢"), "age-4-6": ("4〜6歳", "年齢"),
    "age-any": ("年齢を問わず", "年齢"),
    "morning": ("朝", "場面"), "meal": ("食事", "場面"), "bedtime": ("寝る前", "場面"),
    "hoikuen": ("保育園", "場面"), "asobi": ("遊び", "場面"), "kaimono": ("買うか迷う", "場面"),
    "iraira": ("イライラ", "気持ち"), "jiko": ("自己嫌悪", "気持ち"),
    "fuan": ("不安", "気持ち"), "tsukare": ("疲れ", "気持ち"),
    "kyodai": ("きょうだい", "関係"), "papa": ("パパ", "関係"),
}
AXES = ["年齢", "場面", "気持ち", "関係"]

CAT_DESC = {
    "kimochi": "怒鳴ってしまった、イライラが止まらない、ひとりで抱えている",
    "seikatsu": "寝かしつけ、朝の支度、ごはん、歯みがき",
    "kodomo": "イヤイヤ期、赤ちゃん返り、保育園の朝、かんしゃく",
    "asobi": "知育おもちゃ、動画、絵本",
}

CATEGORIES = {
    "kimochi": "気持ちがしんどい日に",
    "seikatsu": "毎日の生活",
    "kodomo": "子どもの様子",
    "asobi": "遊びと道具",
}


def popular_slugs() -> list[str]:
    """Web Analytics の実測ページビュー順。取れなければ空（架空の人気順は作らない）。"""
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        from web_analytics import fetch  # noqa: PLC0415
        rows = fetch(30)
    except Exception:  # noqa: BLE001
        return []
    from collections import Counter
    c: Counter[str] = Counter()
    for r in rows:
        path = r["dimensions"]["requestPath"]
        if path.startswith("/kosodachi/") and path.count("/") == 2:
            c[path.rsplit("/", 1)[-1]] += r["count"]
    return [s for s, _ in c.most_common()]


# ひらがなで打っても見つかるように、本文に出てくる漢字の語に読みを足す（検索用）
YOMI = {"寝": "ねない ねる ねかしつけ", "食": "たべない たべる", "怒": "おこる おこってしまう", "怒鳴": "どなる",
        "泣": "なく なきやまない", "朝": "あさ", "保育園": "ほいくえん", "歯": "はみがき", "風呂": "おふろ",
        "着替": "きがえ", "遊": "あそび あそぶ", "噛": "かむ かみつく", "嘘": "うそ", "疲": "つかれた つかれる",
        "叩": "たたく", "絵本": "えほん", "動画": "どうが", "夫": "おっと だんな", "昼寝": "ひるね", "夜泣": "よなき",
        "抱っこ": "だっこ", "歩": "あるく あるかない", "片づけ": "かたづけ", "約束": "やくそく", "発達": "はったつ",
        "言葉": "ことば", "指": "ゆびしゃぶり", "菓子": "おかし", "上の子": "うえのこ", "褒": "ほめる", "不安": "ふあん"}


def yomi(text: str) -> str:
    return " ".join(v for k, v in YOMI.items() if k in text)


def fm_parse(text: str) -> tuple[dict, str]:
    parts = text.split("---", 2)
    meta = {}
    for line in parts[1].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, parts[2].lstrip("\n")


def inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


def _join(lines: list[str]) -> str:
    """原稿の改行は、文の終わり（。！？」）のときだけ改行として残す。
    文の途中の改行はつなぐ（スマホ幅で二重に折れて読みにくかった・2026-12-15）。"""
    out = ""
    for i, x in enumerate(lines):
        out += inline(x)
        if i < len(lines) - 1:
            out += "<br>" if x.rstrip().endswith(("。", "！", "？", "」", "）", "…")) else ""
    return out


def _talk(lines: list[str]) -> str:
    """> 子ども「みて」 → 吹き出し。話者が子どもなら左、それ以外は右。"""
    ps = []
    for x in lines:
        m = re.match(r"^(.{1,12}?)(「.+」)\s*$", x)
        if m:
            who, said = m.group(1).strip(), m.group(2)[1:-1]
            cls = "kid" if re.search(r"子ども|子供|赤ちゃん|娘|息子|上の子|下の子", who) else "oya"
            ps.append(f'<p class="{cls}"><span class="who">{inline(who)}</span>{inline(said)}</p>')
        else:
            ps.append(f'<p class="oya">{inline(x)}</p>')
    return '<div class="talk">' + "".join(ps) + "</div>"


def md_to_html(md: str) -> str:
    out, para, mode = [], [], None

    def flush():
        nonlocal para, mode
        if para:
            if mode == "ul":
                out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in para) + "</ul>")
            elif mode == "bq":
                out.append(_talk(para))
            else:
                out.append("<p>" + _join(para) + "</p>")
        para, mode = [], None

    for line in md.split("\n"):
        if not line.strip():
            flush()
        elif line.startswith("# "):
            flush()  # h1 はテンプレ側で出すので本文からは落とす
        elif line.startswith("## "):
            flush(); out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("### "):
            flush(); out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.strip() == "---":
            flush(); out.append("<hr>")
        elif line.startswith("> "):
            if mode != "bq":
                flush(); mode = "bq"
            para.append(line[2:])
        elif line.startswith("- "):
            if mode != "ul":
                flush(); mode = "ul"
            para.append(line[2:])
        else:
            if mode != "p":
                flush(); mode = "p"
            para.append(line)
    flush()
    return "\n".join(out)


FONT = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700&display=swap">')
TOPBAR = """  <header class="top">
    <a class="brand" href="/"><img src="/matcher/logo.svg" alt="">ひだまりこそだち</a>
    <nav><a href="/kosodachi/">読みもの</a><a href="/matcher/">タイプ診断</a><a href="/soudan/">相談先</a></nav>
  </header>"""
FOOTER = """  <footer>
    <p><a href="/">トップ</a> ・ <a href="/kosodachi/">読みもの</a> ・ <a href="/kosodachi/all">すべての読みもの</a> ・
      <a href="/soudan/">頼れる相談先</a> ・ <a href="/matcher/">タイプ診断</a> ・
      <a href="/about/">このサイトについて</a> ・
      <a href="https://note.com/hidamari_sodachi" target="_blank" rel="noopener">note の連載</a> ・
      <a href="/privacy/">プライバシーについて</a></p>
    <p style="margin-top:10px">このサイトの読みものと診断は、教育・発達に関する複数の考え方をもとにしています。
      医療・心理の診断や治療にかわるものではありません。
      気がかりが強いときは、地域の保健センター、子育て支援センター、小児科にご相談ください。</p>
  </footer>"""
SEARCH_JS = """<script type="module">
// 困りごとの言葉で読みものをさがす（articles.json を読んで、その場で絞る）
const box = document.getElementById("q"), out = document.getElementById("hits"), rest = document.getElementById("rest");
const items = await fetch("/kosodachi/articles.json").then(r => r.json()).catch(() => []);
const esc = s => s.replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const kana = s => s.toLowerCase().replace(/[\\u30a1-\\u30f6]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60)).replace(/\\s+/g, "");
function run() {
  const words = box.value.trim().split(/[\\s　]+/).filter(Boolean).map(kana);
  if (!words.length) { out.innerHTML = ""; rest.hidden = false; return; }
  const hit = items.filter(a => { const t = kana(a.title + a.description + (a.kw || "")); return words.every(w => t.includes(w)); })
    .sort((x, y) => words.some(w => kana(y.title).includes(w)) - words.some(w => kana(x.title).includes(w)));
  rest.hidden = true;
  out.innerHTML = hit.length
    ? `<p class="hint">${hit.length}本 見つかりました</p><div class="rows">` + hit.map(a =>
        `<a class="row" href="/kosodachi/${a.slug}"><img src="${a.img}" alt="" loading="lazy"><div><b>${esc(a.title)}</b><span>${esc(a.meta)}</span></div></a>`).join("") + "</div>"
    : `<p class="empty">その言葉の読みものは、まだありません。<br>「寝ない」「イヤイヤ」「ごはん」など、短い言葉でためしてみてください。</p>`;
}
box.addEventListener("input", run);
document.querySelectorAll("[data-q]").forEach(b => b.addEventListener("click", () => { box.value = b.dataset.q; run(); box.scrollIntoView({block:"center"}); }));
const q0 = new URLSearchParams(location.search).get("q"); if (q0) { box.value = q0; run(); }
</script>"""


TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} | ひだまりこそだち</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{site}{img}">
<meta property="og:site_name" content="ひだまりこそだち">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/matcher/logo.svg">
<link rel="stylesheet" href="/matcher/style.css">
""" + FONT + """
<link rel="stylesheet" href="/kosodachi/site.css">
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"Article","headline":{title_json},
"description":{desc_json},"datePublished":"{date}","inLanguage":"ja","image":"{site}{img}",
"publisher":{{"@type":"Organization","name":"ひだまりこそだち"}},
"mainEntityOfPage":"{url}"}}
</script>
</head>
<body class="yomi">
<div class="wrap">
""" + TOPBAR + """
  <p class="crumb"><a href="/kosodachi/category/{cat_slug}">{cat_name}</a></p>
  <h1>{title}</h1>
  <p class="meta">{meta_line}</p>
  <img class="hero-img" src="{img}" alt="" width="1200" height="675">
  <div class="story">
{body}
  </div>
  <div class="chips">{tags_html}</div>
{related}
""" + FOOTER + """
</div>
</body>
</html>
"""


INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{page_title} | ひだまりこそだち</title>
<meta name="description" content="{lead}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title} | ひだまりこそだち">
<meta property="og:description" content="{lead}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/matcher/logo.svg">
<link rel="stylesheet" href="/matcher/style.css">
""" + FONT + """
<link rel="stylesheet" href="/kosodachi/site.css">
</head>
<body class="yomi">
<div class="wrap">
""" + TOPBAR + """
  <h1>{title}</h1>
  <p class="lead">{lead}</p>
{body}
  <div class="cta">
    <b>わが家のこそだちタイプ診断</b>
    <p>18問・約3分。お名前もメールアドレスもいりません。<br>わが家の子育てが、8つのタイプのどれに近いかをお返しします。</p>
    <a href="/matcher/">診断をはじめる</a>
  </div>
""" + FOOTER + """
</div>
{script}
</body>
</html>
"""


def render_index(**kw) -> str:
    """一覧系ページのHTML。page_title を省くと title と同じにする（H1は語りかけ、titleは検索語）。"""
    kw.setdefault("page_title", kw["title"])
    kw.setdefault("script", "")
    return INDEX_TEMPLATE.format(**kw)


def main() -> None:
    show_draft = "--all" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    meta_list = []
    for f in sorted(SRC.glob("*.md")):
        meta, body = fm_parse(f.read_text(encoding="utf-8"))
        if meta.get("status") != "published" and not show_draft:
            print(f"  skip（{meta.get('status')}）: {f.name}")
            continue
        if not show_draft and meta.get("date", "") > _today():
            print(f"  skip（予約 {meta.get('date')}）: {f.name}")
            continue
        slug = meta["slug"]
        # スマホ幅では 1行あたり約11字。17字前後を超えると文節の途中で折り返りやすく、
        # Google の検索結果でも約30字で切られる（2026-09-30 実測して決めた上限）。
        if len(meta["title"]) > 20:
            print(f"  ⚠ タイトルが長い（{len(meta['title'])}字）: {meta['title']}"
                  f"\n     → スマホで途中改行しやすい。17字前後に縮める")
        url = f"{SITE}/kosodachi/{slug}"
        import json as _json
        cat = meta.get("category", "kimochi")
        tags = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
        # 絵：記事ごとの絵（web/kosodachi/img/<slug>.jpg）があればそれ、無ければカテゴリの絵
        img = (f"/kosodachi/img/{slug}.jpg" if (OUT / "img" / f"{slug}.jpg").exists()
               else f"/kosodachi/img/cat-{cat}.jpg")
        chars = len(body.replace("\n", ""))
        bits = [f"約{max(2, round(chars / 450))}分で読めます"]
        ages = [TAGS[t][0] for t in tags if t.startswith("age-") and t in TAGS]
        if ages:
            bits.append("・".join(ages))
        meta_line = " ／ ".join(bits)
        page = TEMPLATE.format(
            img=img, meta_line=meta_line,
            cat_slug=cat, cat_name=html.escape(CATEGORIES.get(cat, "読みもの")),
            tags_html="".join(
                f'<a href="/kosodachi/tag/{t}">'
                f'{html.escape(TAGS.get(t, (t, ""))[0])}</a>' for t in tags),
            related="{related}",
            title=html.escape(meta["title"], quote=True),
            desc=html.escape(meta.get("description", ""), quote=True),
            url=url, site=SITE, date=meta.get("date", ""),
            title_json=_json.dumps(meta["title"], ensure_ascii=False),
            desc_json=_json.dumps(meta.get("description", ""), ensure_ascii=False),
            body=md_to_html(body),
        )
        made.append((slug, meta["title"]))
        meta_list.append({"slug": slug, "title": meta["title"],
                          "description": meta.get("description", ""),
                          "category": cat, "tags": tags, "date": meta.get("date", ""),
                          "img": img, "meta": meta_line,
                          "kw": meta.get("search_intent", "") + " " + yomi(meta["title"] + meta.get("search_intent", "") + meta.get("description", "")),
                          "chars": len(body.replace("\n", "")),
                          "theory": meta.get("theory", ""), "page": page})
    # ---- 一覧・カテゴリ・タグのページを生成 ----
    import json as _j

    def card(a: dict, show_date: bool = False) -> str:
        """絵が左、題と目安が右の札。説明文は並べない（一覧が文字の壁になっていた・2026-12-15）。"""
        meta = a["meta"] + (f' ／ {a["date"].replace("-", "/")}' if show_date else "")
        return (f'      <a class="row" href="/kosodachi/{a["slug"]}">'
                f'<img src="{a["img"]}" alt="" loading="lazy" width="192" height="144">'
                f'<div><b>{html.escape(a["title"])}</b><span>{html.escape(meta)}</span></div></a>')

    def rows(items: list[dict], show_date: bool = False) -> str:
        return '    <div class="rows">\n' + "\n".join(card(x, show_date) for x in items) + "\n    </div>"

    by_date = sorted(meta_list, key=lambda a: (a["date"], a["slug"]), reverse=True)
    pops = popular_slugs()
    by_pop = [a for s_ in pops for a in meta_list if a["slug"] == s_]

    # 記事ページ（関連記事・タグ表示を差し込んでから書き出す）
    for a in meta_list:
        rel = [x for x in by_date if x["slug"] != a["slug"] and x["category"] == a["category"]][:3]
        block = ('  <div class="cta">\n    <b>わが家のこそだちタイプ診断</b>\n'
                 '    <p>18問・約3分。お名前もメールアドレスもいりません。<br>'
                 'わが家の子育てが、8つのタイプのどれに近いかをお返しします。</p>\n'
                 '    <a href="/matcher/">診断をはじめる</a>\n  </div>\n')
        block += ("  <h2>つづけて読むなら</h2>\n" + rows(rel) + "\n") if rel else ""
        block += ('  <div class="boxnote"><p>読むより、誰かに話したいときは、<a href="/soudan/">頼れる相談先</a>もあります。'
                  '「まだそこまでではない」と思う段階で使って大丈夫です。</p></div>\n')
        block += ('  <div class="boxnote">\n'
                  '    <p class="ttl">この記事について</p>\n'
                  f'    <p>参考にした考え方：{html.escape(a["theory"]) if a["theory"] else "—"}</p>\n'
                  f'    <p>最終更新：{a["date"].replace("-", "/")}</p>\n'
                  '    <p>書いているのは、0〜6歳の子と過ごす人のための小さなメディア「ひだまりこそだち」です。'
                  '専門家の監修は受けていません。医療や発達の判断が必要なことは、'
                  '<a href="/soudan/">相談先</a>をご案内しています。'
                  '<a href="/about/">編集方針</a></p>\n'
                  '  </div>\n')
        (OUT / f'{a["slug"]}.html').write_text(a["page"].replace("{related}", block), encoding="utf-8")

    (OUT / "articles.json").write_text(
        _j.dumps([{k: a[k] for k in ("slug", "title", "description", "category", "tags", "date", "img", "meta", "kw")}
                  for a in by_date], ensure_ascii=False, indent=2), encoding="utf-8")

    def cat_cards() -> str:
        out = ['    <div class="cats">']
        for cs, cn in CATEGORIES.items():
            items = [a for a in meta_list if a["category"] == cs]
            if not items:
                continue
            out.append(f'      <a href="/kosodachi/category/{cs}"><img src="/kosodachi/img/cat-{cs}.jpg" alt="" loading="lazy">'
                       f'<b>{cn}</b><span>{html.escape(CAT_DESC.get(cs, ""))}（{len(items)}本）</span></a>')
        out.append("    </div>")
        return "\n".join(out)

    def tag_block() -> str:
        out = []
        for axis in AXES:
            chips = []
            for t, (label, ax) in TAGS.items():
                if ax != axis:
                    continue
                n = len([a for a in meta_list if t in a["tags"]])
                if n:
                    chips.append(f'<a href="/kosodachi/tag/{t}">{html.escape(label)}<span class="n">{n}</span></a>')
            if chips:
                out.append(f'  <p class="axis">{axis}でさがす</p>\n  <div class="chips">{"".join(chips)}</div>')
        return "\n".join(out)

    def search_block(words: list[str]) -> str:
        return ('  <div class="search"><input id="q" type="search" placeholder="困っていることを入れる（例：寝ない）" '
                'aria-label="読みものをさがす" autocomplete="off"></div>\n'
                '  <div class="chips">' + "".join(f'<button type="button" data-q="{w}">{w}</button>' for w in words)
                + '</div>\n  <div id="hits"></div>')

    WORDS = ["寝ない", "イヤイヤ", "ごはん", "朝", "イライラ", "保育園", "きょうだい", "動画"]

    # ---- 一覧トップ：困りごと起点を最上部に（2026-10-01 UXレビュー反映）----
    pick = next((a for a in by_date if a["slug"] == "donatte-shimatta"), by_date[0])
    body = (search_block(WORDS) + '\n  <div id="rest">\n'
            f'  <h2>困りごとからさがす</h2>\n{cat_cards()}\n'
            f'  <h2>新しい読みもの</h2>\n{rows(by_date[:6], show_date=True)}\n'
            f'  <a class="more" href="/kosodachi/all">すべての読みもの（{len(by_date)}本）</a>\n'
            f'  <h2>まず読んでほしい一本</h2>\n{rows([pick])}\n'
            f'  <h2>年齢や場面でさがす</h2>\n{tag_block()}\n'
            f'  <div class="boxnote" style="margin-top:30px"><p class="ttl">読むより、誰かに話したいとき</p>'
            f'<p>ひとりで抱えなくても大丈夫です。無料で使える<a href="/soudan/">相談先</a>をまとめています。</p></div>\n'
            '  </div>\n')
    (OUT / "index.html").write_text(
        render_index(
            title="いま困っていること、ありますか？",
            page_title="子育ての読みもの一覧",
            lead="寝かしつけ、イヤイヤ、イライラ。2〜3分で読める、子育ての読みものを集めています。",
            body=body, canonical=f"{SITE}/kosodachi/", script=SEARCH_JS,
            og="https://hidamari-kosodachi.com/og/kosodachi.png"), encoding="utf-8")

    # ---- すべての読みもの ----
    all_body = ""
    for cs, cn in CATEGORIES.items():
        items = [a for a in by_date if a["category"] == cs]
        if items:
            all_body += f"  <h2>{cn}（{len(items)}本）</h2>\n" + rows(items) + "\n"
    (OUT / "all.html").write_text(
        render_index(title=f"すべての読みもの（{len(by_date)}本）",
                              lead="カテゴリごとに並べています。",
                              body=all_body, canonical=f"{SITE}/kosodachi/all",
                              og="https://hidamari-kosodachi.com/og/kosodachi.png"), encoding="utf-8")

    # ---- カテゴリ別 ----
    (OUT / "category").mkdir(exist_ok=True)
    for cs, cn in CATEGORIES.items():
        items = [a for a in by_date if a["category"] == cs]
        if not items:
            continue
        (OUT / "category" / f"{cs}.html").write_text(
            render_index(title=cn, lead=CAT_DESC.get(cs, "") + f"／{len(items)}本",
                                  body=rows(items),
                                  canonical=f"{SITE}/kosodachi/category/{cs}",
                                  og="https://hidamari-kosodachi.com/og/kosodachi.png"), encoding="utf-8")

    # ---- タグ別 ----
    (OUT / "tag").mkdir(exist_ok=True)
    all_tags = sorted({t for a in meta_list for t in a["tags"]})
    for t in all_tags:
        items = [a for a in by_date if t in a["tags"]]
        label = TAGS.get(t, (t, ""))[0]
        (OUT / "tag" / f"{t}.html").write_text(
            render_index(title=label, lead=f"「{label}」の読みもの {len(items)}本",
                                  body=rows(items),
                                  canonical=f"{SITE}/kosodachi/tag/{t}",
                                  og="https://hidamari-kosodachi.com/og/kosodachi.png"), encoding="utf-8")

    top_body = ('  <img class="hero-img" src="/kosodachi/img/hero.jpg" alt="" width="1200" height="675">\n'
                + search_block(WORDS) + '\n  <div id="rest">\n'
                f'  <h2>困りごとからさがす</h2>\n{cat_cards()}\n'
                f'  <h2>新しい読みもの</h2>\n{rows(by_date[:5], show_date=True)}\n'
                f'  <a class="more" href="/kosodachi/">読みものをもっと見る（{len(by_date)}本）</a>\n'
                '  <h2>連載「となりの考え方」</h2>\n'
                '  <div class="boxnote"><p>教育や発達の考え方を、毎日ひとつ、暮らしの言葉にして note に書いています。</p>'
                '<p><a href="https://note.com/hidamari_sodachi" target="_blank" rel="noopener">note で読む</a></p></div>\n'
                '  </div>\n')
    (ROOT / "web/index.html").write_text(
        render_index(
            title="子育ての考え方を、親のことばに",
            page_title="0〜6歳の子育ての読みものとタイプ診断",
            lead="0〜6歳の子どもと過ごすパパ・ママのための、ちいさな読みものの部屋です。困っていることから、2〜3分で読めます。",
            body=top_body, canonical=f"{SITE}/", script=SEARCH_JS,
            og="https://hidamari-kosodachi.com/og/matcher.png"), encoding="utf-8")

    print(f"[OK] 記事{len(made)}本 / カテゴリ{len([c for c in CATEGORIES if any(a['category']==c for a in meta_list)])} / タグ{len(all_tags)}軸分類 を生成")
    for s_, t_ in made:
        print(f"  /kosodachi/{s_}  {t_}")


if __name__ == "__main__":
    main()

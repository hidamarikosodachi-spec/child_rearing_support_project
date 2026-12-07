---
tags: [site, search, setup]
status: waiting_owner
date: 2026-12-07
related: [[domain_setup]] [[web_growth_strategy_v1]]
---

# Search Console を Claude から読めるようにする手順

> **いまの状態**：Search Console の登録と sitemap の送信は 2026-09-30 に完了している（[[domain_setup]]）。データは Google 側に溜まっているが、オーナーのアカウントでしか見られない。
> **これでできるようになること**：`scripts/search_console.py` が、検索語・ページごとの表示回数とクリック、記事が検索に載っているかどうかを読める。読み取り専用で、サイトの設定は変えられない権限にする。
> **オーナーの作業**：1回だけ・10分ほど。費用はかからない。

## 手順（オーナー）

Search Console に登録したのと同じ Google アカウントで行う。

1. https://console.cloud.google.com/ を開き、プロジェクトを新しく作る（名前は `hidamari` など何でもよい）。
2. 上の検索欄で「Google Search Console API」を探して開き、「有効にする」を押す。
3. 左のメニュー「IAM と管理」→「サービス アカウント」→「サービス アカウントを作成」。名前は `search-console-reader` など。ロールの選択は飛ばして「完了」。
4. 作ったサービスアカウントを開き、「鍵」タブ →「キーを追加」→「新しい鍵を作成」→「JSON」。JSON ファイルが1つダウンロードされる。
5. そのファイルを、このリポジトリの `.auth/gsc_service_account.json` という名前で置く（`.auth/` は git に入らない）。
6. https://search.google.com/search-console を開き、`hidamari-kosodachi.com` のプロパティで「設定」→「ユーザーと権限」→「ユーザーを追加」。
   - メールアドレス：サービスアカウントのアドレス（`…@….iam.gserviceaccount.com`。JSON の `client_email` と同じ）
   - 権限：**制限付き**（読むだけ）
7. Claude に「置いた」と一言。

## つまずきそうな点

- 手順4で「サービス アカウント キーの作成が無効になっています」と出た場合は、組織のポリシーで止められている。個人の Google アカウントなら通常は出ない。出たら画面の文言をそのまま教えてほしい。
- 手順6の追加は、プロパティの**所有者**でないとできない。
- JSON の鍵は秘密情報。チャットやメールに貼らない。置き場所は `.auth/` だけ。

## 置いたあとに Claude がやること

- `search_console.py` で直近28日の検索語・ページを取得し、`--inspect` で記事が検索に載っているかを1本ずつ調べる。
- 結果を `docs/insights/search_console.md` に保存し、週次レビューで「載っていない／表示されない／押されない」のどれなのかを報告する。
- それを見てから、止めているサイト記事の予約補充を再開するか決める。

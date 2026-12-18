# 引継書（このリポジトリを担当する AI 向け）

最終更新: 2026-12-18（Claude）。作業した AI はこの行の日付と名前も更新すること。新しく作業を始める AI は、**まずこのファイルを全部読み**、
次に `CLAUDE.md` の該当する節を読んでから手を付けること。`CLAUDE.md` は設計判断と「やってはいけないこと」の
詳細な記録（約1,700行）で、このファイルはその入口と要点。

---

## 1. これは何か

- 個人用の株分析・資産管理サイト（Django 5.2 / PostgreSQL 17 / Python 3.10）。利用者は本人1人。
- 主な機能: 銘柄カルテ（`karte`）・売買日記と短期トレード（`diary`）・ポートフォリオ（`portfolio`）・
  支出分析（`spending`）・マクロ指標とセクター分析（`japan_kabu`）・カレンダー（`market_calendar`）・監視（`watch`）。
- **主戦場は米国株**（2026-09 にユーザーが方針転換）。国内株の機能は程々でよい。
- 本人はほぼ PC で見る。スマホは補助（スマホ表示を直すときも **PC の見た目は変えない** のが約束）。

## 1.5 運用（ユーザーの決定・2026-12-18）

- **3台の AI が時間をずらして交代で担当する。同時には作業しない**。
  **このファイルは3台の AI が順番に上書きして回す共有の申し送り**。担当が終わるたびに最後の担当が書き換えるので、
  いつ読んでも「いまの状態」と「直前の担当からの申し送り」が分かる状態に保つこと（順番はユーザーが管理する）。
- 前の担当とは会話がつながっていない。**引き継げるのはこのファイル（とくに「7. 直近の状態」「9. 作業ログ」）と `CLAUDE.md`・git の履歴だけ**。
- 始めるとき: `git pull` → このファイルを読む → 作業ログの先頭（前の担当の申し送り）を確認する。
- 終えるとき: 「7. 直近の状態」を上書き → 「9. 作業ログ」の先頭に1件追記 → 触ったファイルだけコミットして push。
  **push と記録を済ませずに終えない**（途中で終わるときも「残っていること」に書く）。

## 2. 最初に読むもの（この順）

1. このファイル
2. `CLAUDE.md` の「⚠️ 最重要: データベース回り」「🔄 データ更新バッチ」「🚀 初回デプロイ手順」
3. 触る機能の節（例: 短期トレードなら「🎯 短期トレード」「🎮 練習」と末尾の「既知のハマりどころ」）
4. 支出分析を触るなら `docs/SPENDING_DICTIONARY.md` も

`AGENTS.md` はこのファイルへの案内だけ。**仕様の正本は `CLAUDE.md`**。

## 3. ユーザーとの約束（必ず守る）

ユーザー本人の言葉（変えないこと）:

- 「私の資産額や出金履歴が公開されても問題はないのですが、**出金する権限が流出するのは困ります**」
  → 証券・銀行・楽天などの **ID/パスワードをサーバーにもリポジトリにも置かない**。CSV は本人がダウンロードしてアップロードする。
  リポジトリは **public**。`config.json`（APIキー・DB接続・SECRET_KEY）は gitignore 済みで、コードに秘密を書かない。
- 「**自動のようなシステムは極力控えたい**」→ 自動ログイン・スクレイピングは不採用。売買や約定の確定も本人がボタンを押す。
- 「**実際の売買データと練習とが混在しないよう**くれぐれも注意」
  → `Trade.strategy` が `contra`（本物）と `practice`（練習）。取引を触る POST は必ず
  `get_object_or_404(Trade, pk=..., strategy=...)` でページの戦略に縛る。集計も必ず strategy で絞る。
- 「**他のディレクトリの改善案が出てくるのは本意ではありません**」→ 頼まれたこと・このプロジェクトの範囲で作業する。

作業の進め方の好み:

- 返答は **結論から・短く**。専門用語は避け、日本語で。
- 「相談です」「実装はまだ控えて」と言われたら **案を出して止まる**（実装しない）。
- 判断の分かれる点は案を2つ程度に絞り、**おすすめを1つ**示して決めてもらう。
- 本番データを直す・消す前は内容を見せて確認する。直すときは事前にバックアップ（`dumpdata`）を取る。

## 4. 環境

| | 場所 |
|---|---|
| ローカル（Windows） | `C:\Users\matsuyama\Desktop\study\web_kabuanalize`（`venv\Scripts\python`） |
| GitHub | https://github.com/hideonSOS/web_analize （public） |
| 本番サーバー | `ssh root@160.251.215.92`、実体 `/srv/web_analize`、サービス `web_analize.service`、`https://160.251.215.92/` |

- **ローカル DB にはデータがほとんど無い**（短期トレードの取引も 0 件）。画面を本物のデータで確かめたいときは、
  本番で test Client を使って HTML を取り出し、ローカルの静的ファイルとして開くのが早い（下の 6.）。
- ローカルのプレビューは `.claude/launch.json` の `web_kabuanalize`（ポート 8000）。

## 5. 反映（デプロイ）

- **GitHub に push すれば、サーバーの cron（`scripts/auto_deploy.sh`・5分ごと）が pull → migrate → collectstatic → restart する。**
  ユーザー向けには `push_to_server.bat`（ダブルクリックで push）がある。
- すぐ反映したいときは手動で:
  ```bash
  ssh root@160.251.215.92 "cd /srv/web_analize && git pull -q && ./venv/bin/python manage.py migrate && ./venv/bin/python manage.py collectstatic --noinput && systemctl restart web_analize.service"
  ```
- **サーバーで直接ファイルを編集しない**（次の pull が衝突する）。`settings.py` を環境ごとに編集しない（差は `config.json` で与える）。
- 反映後の確認（本番は `HTTP_HOST` と `secure=True` が必須。無いと 400/301 になり「壊れた」と誤診する）:
  ```bash
  ssh root@160.251.215.92 "cd /srv/web_analize && ./venv/bin/python manage.py shell -c \"
  from django.test import Client
  from django.contrib.auth import get_user_model
  c=Client(); c.force_login(get_user_model().objects.first())
  print(c.get('/diary/contra/', HTTP_HOST='160.251.215.92', secure=True).status_code)\""
  ```
- CSS/JS の反映確認: `curl -sk https://160.251.215.92/static/diary/js/contra.js | grep -c <新しく入れた文字列>`

## 6. 作業の作法（実際に事故った・手間取った点）

- **コミットメッセージは日本語で要点を1行**。末尾に共同作業者の行（Claude は `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`）。
  `git add` は自分が触ったファイルだけ（作業ツリーには `_to_delete/`・CSV・PDF など無関係な未追跡ファイルがある）。
- **変更したら `CLAUDE.md` に1段落追記**する（日付・ユーザーの指示の要旨・やったこと・戻してはいけない理由）。
  これまでの全作業がこの形で残っている。
- テンプレート・CSS・JS は **CRLF のファイルが多い**。置換スクリプトで書き換えるときは改行コードを保って書き戻す。
  置換後は grep で本当に変わったか確かめる（エスケープの取り違えで黙って当たらなかった事故あり）。
- Windows のコンソールは cp932。Python の出力は `PYTHONIOENCODING=utf-8` を付ける。
- `migrations/` は必ずコミットする。`scripts/*.sh` を新しく足したら `git update-index --chmod=+x`。
- Django テンプレートの `{# #}` は1行専用。複数行は `{% comment %}`。
- **試験はロールバックするトランザクションの中で**: `with transaction.atomic(): ... transaction.set_rollback(True)`、
  外部取得（yfinance）を呼ぶ `call_command` は `mock.patch('django.core.management.call_command')` で止める。
- 画面の確認は、本番の HTML を `/tmp` に保存 → `scp` で `diary/static/diary/zz_*.html` に置いてローカルのプレビューで開く。
  **確認が終わったら `zz_*.html` は必ず消す**（コミットしない）。スマホ幅は 375px で、横スクロールが出ていないか
  （`document.documentElement.scrollWidth === innerWidth`）を見る。

## 7. 直近の状態（2026-12-18 時点）

### 短期トレード（`/diary/contra/`）と練習（`/diary/practice/`）— 最近いちばん手を入れている所

- 入力は売買日記（`/diary/`）に統一。短期トレードのページは結果の追跡と成績だけ。
- **買い増し（ナンピン）は1つの玉に平均取得単価（移動平均法）でまとめる**（2026-12-18・案B）。
  - 同じ銘柄の短期トレードを保有中に「買い」を記録すると、追跡チェックが無くても玉に足される。
  - 「売り」は日記の株数だけ売る＝`TradeExit` 1件。損益は「その時の売却価格 − その時点の平均取得単価」。
  - **勝率・損益の集計単位は売り1回（`TradeExit`）**。銘柄ではまとめない（ユーザー指示）。
  - 平均・線・各売りの損益は `diary/contra.py` の `rebuild_position(t)` が買いの日記と売りを時系列に再生して作る。
    **買い・売りの追加／修正／削除のあとは必ず `rebuild_position` を通す。**
  - 練習ページは対象外（1回の買い・全株売り。ただし決済は `TradeExit` 1件として記録するので集計の経路は同じ）。
- 保有中の先頭に「保有のまとめ」（株数・投資額・評価額・含み損益・構成比。`_holdings.html`）。
- ルール: 損切り −5%・利確は +5/+7/+10% から選ぶ・期限20日・建値ストップは利確 +10% の玉だけ。判定はザラ場（日足の高値・安値）。
- スマホでは保有を1行要約に畳み、タップで開く（`contra.js`）。
- 日足（`TradeBar`）には取得日より前の足も入っている。**保有中の判定に使うときは `date__gte=entry_date` で絞る。**

### 主なファイル（diary アプリ）

| ファイル | 役割 |
|---|---|
| `diary/models.py` | `DiaryEntry`（日記）・`Trade`（玉）・`TradeExit`（売り1回）・`TradeBar`（日足）・`TradeNote`（心情）・`LimitOrder`（指値） |
| `diary/contra.py` | 短期トレードの計算全部（玉の作成・買い増し・売り・`rebuild_position`・成績 `stats`・チャート・保有のまとめ） |
| `diary/views.py` | 日記（`index`・`create`・`fix`・`delete`）・短期トレード（`contra`）・練習（`practice`） |
| `diary/templates/diary/_position.html` | 保有中の1玉（両ページ共通） |
| `diary/templates/diary/_reflect_item.html` | 振り返りの1件（両ページ共通） |
| `diary/static/diary/js/contra.js` / `css/contra.css` | 両ページ共通の JS / CSS |
| `diary/report.py` / `report_pdf.py` | 心情ログの印刷・PDF |

### 未解決・保留

- 本番データの誤り: SOXL の過去の取引（10/19 の買い・$102.66）の **売りの記録が 9/20** になっていて、買いより前の日付で決済されている。
  ユーザーに正しい日付を確認中。直すときは日記の売り（DiaryEntry）の日時を直してから `rebuild_position`。
- 提案したが未着手（ユーザーの指示待ち）: 「今日やること」の一覧（期限超過・線に触れた玉）、利確率ごとの勝率（いまは最低勝率を一律 35% と比較）、
  保有全体の損切り時の合計損失、早期利確の答え合わせ。
- 本番の作業前バックアップ: `/srv/web_analize/backups/diary_before_avg_20261218.json`（買い増し統合の前の diary 全データ）。

## 8. 迷ったら

- 仕様の経緯・「戻さないこと」は `CLAUDE.md` を検索する（例: `grep -n "戻さないこと" CLAUDE.md`）。
- 分からないことはユーザーに短く聞く。推測で本番データを触らない。

## 9. 作業ログ（新しいものを上に。作業を終えた AI が必ず1件追記する）

書式（見本）:

```
### YYYY-MM-DD ／ 担当: <AIの名前>
- 依頼: <ユーザーの依頼を一言で>
- やったこと: <要点。変えたファイル>
- 本番反映: 済み／未（理由）
- 確認したこと: <テスト・画面の確認>
- 残っていること・注意: <未解決・次の人への申し送り。無ければ「なし」>
```

### 2026-12-18 ／ 担当: Claude
- 依頼: 短期トレードの買い増しを1つの玉に（平均取得単価）・一部売却は売り1回ずつ・保有株数のまとめ表示・他の AI 向け引継書
- やったこと: `TradeExit`（0024）と `contra.rebuild_position` を追加し、売買日記・短期トレード・成績の集計を売り1回単位に変更。
  保有のまとめ（`_holdings.html`）。本番の SOXL 3玉を1玉に統合。`docs/HANDOVER_FOR_AI.md` と `AGENTS.md` を作成
- 本番反映: 済み
- 確認したこと: 買い3回・売り2回・修正・削除の一連をロールバック付きで試験。移行前後で成績（9件・5勝4敗・−$26.87）が一致。PC・スマホ幅の表示
- 残っていること・注意: SOXL の過去の取引（10/19 の買い）の売りが 9/20 になっている誤り（ユーザーに日付を確認中）。「7. 未解決・保留」も参照

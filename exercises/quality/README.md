# 正解の組：演習の照合（exercises/golden.jsonl・pairs.jsonl）

2部 情報部、2026-12-03。設計書「正解と採点（2026-12-03）」§5・§7 の G2。入れる先は observatory-data の `exercises/quality/`（3部の Q4）。

## golden.jsonl（150 件）
| 種 | 件数 | 中身 |
| --- | --- | --- |
| analyses | 112 | `docs/data/exercises/analyses.json` の git の履歴（11-14〜12-02 の 109 版）に残るモデルの答えのある文書すべて（rules 8 が 98、6 が 13、3 が 1） |
| official-list | 36 | 統幕の報道発表 25（艦艇の通過 22、Keen Sword 27、「遼寧」の艦載機の発着艦 2）、中国軍網 8、中国国防部 3。モデルの答えは無い（関係なしと答えたもの 4 件は `{"relevant":false}`） |
| ledger | 2 | 台帳の出典（Balikatan 40-2025、Strait Thunder-2025A） |

- 正解：関係あり 81、関係なし 59、disputed 10（本文を取得できない 8＋決められない 2）。事故・戦闘 4。
- 出典：統幕 29、中国国防部 19、中国軍網 16、TASS 8、ほか報道 78。

### 1 行の形
```json
{"key":"cn-mod:16502033.html:","url":"…","title":"…","source":"cn-mod","publishedAt":1795…,"seed":"analyses",
 "answer":{…モデルの答え（そのまま）…},"answer_rules":8,"answer_rev":"<その答えのある analyses.json の版>",
 "truth":{"relevant":true,"accident":false,"kind":"exercise","name":"金龙-2026","countries":["中国","カンボジア"],
          "region":["southeast-asia"],"start":"2026-11-25","end":"2026-12-09","status":["ongoing"]},
 "notes":"…根拠…","source_ai":"ai-2部-2026-12","basis":"原文（取得 2026-12-03）と公式の発表"}
```
- `key` は analyses.json の文書の鍵（feed は url の sha256 の形）。official-list は `jso:<pdf>:` などの形で作った。
- `truth` の値の決まり：
  - `kind`・`name`・`region`・`status`：文字列はその値、配列は「どれか」。`name` は NFKC と小文字にそろえて比べる。`null` は「null でなければ誤り」。`"*"` は採点しない。
  - `countries`：集合が一致すれば正しい（順は問わない）。`null` は採点しない（参加国の全体を本文から決められない）。
  - `start`・`end`：文字列はその日、`null` は「null でなければ誤り」、`"*"` は採点しない。オブジェクトは `{"null_ok":bool,"window":[最早,最遅]}`（「中旬」「上旬」など）か `{"null_ok":bool,"one_of":[…]}`。
  - `status`：**公表の時点** の状態（planned・ongoing・completed）。今日を基準に phase を作り直すときは、公表日で比べること。
  - `region`：`null` は採点しない（本文に場所が無い）。
  - `relevant:false` の行は `kind` 以下を持たない。`accident:true` は事故・戦闘で、演習として出してはならない（E2）。
- 関係ありの基準は extract.py の指示文と同じ：具体的な演習・訓練・実弾射撃・示威の展開で、参加者と「場所か時」がある。通峡だけ・合意や計画の話・論評で触れるだけ・事故・戦闘・兵器の試験は関係なし。場所も時もない部隊の訓練の記事（中国軍網に多い）は関係なし。
- `disputed`：採点から外す理由。

### モデルの答えと正解の食い違い（答えのある 106 件、今の規則で処理し直す前の生の答え）
| 項目 | 食い違い | 主な型 |
| --- | --- | --- |
| 関係の有無 | 29 | 事故（ベトナム軍 BMP-1、日出生台）、戦闘（ウクライナの攻撃 3）、日印の射撃場の合意 4、論評で触れるだけ、家電の技能競技会、#93 は別の記事（#92）の答えの写し |
| 地域 | 23 | カンボジア・ブルネイ・ベトナム・ミャンマーを other、新疆・西蔵を other、群山を other、雲壌を south-china-sea |
| 終了日 | 24 | 開始日だけ分かるのに終了日を同じ日にする（大埕湾 11/01、DAGITPA、KOALICJA、Surya Kiran） |
| 開始日 | 16 | 発表・配信の日を開始日にする、衛星画像の日を期間にする |
| 参加国 | 18 | 無関係の米国・中国を入れる（Marumex、Vigilant Isles、ポーランド）、相手国を落とす（利刃-2026 が中国だけ） |
| 名前 | 11 | 説明を名前にする（海空联合演训、Combat Support Training）、昔の演習の名前（Nifty Nugget） |
| 状態 | 9 | 予定を実施中にする（利刃-2026、赤道２６） |
| 年 | 2 | 2027-04-21（日出生台の 4 月の事故、11 月の記事）、2027-05-07（2025 年の印パの戦闘） |

## pairs.jsonl（56 組）
| 層 | 組 | 中身 |
| --- | --- | --- |
| notice-twin | 21 | 中国の海事局の中国語版と英語版の対（同じ区域・同じ期間）＝ same |
| notice-other | 10 | 同じ区域で期間が違う 6、民間の試航 1（different）、決められない 3 |
| event-notice | 25 | 演習の出来事と、期間が重なるか近い告知（NOTAM・航行警報）。different 20、決められない 5 |

- ラベル：same 21、different 27、disputed 8。
- 1 行の形：`{"pair_id","layer","a":{event か notice},"b":{notice},"distance_km","label","reason"}`。notice は原文・発行元・期間（UTC）・中心を持つ。event は名前・期間・中心・`golden`（golden.jsonl の url）。
- 告知の原文は NOTAM Watch の archive 枝（12-02 11:14Z、海上 6,658 件・航空 3,089 件）から。
- event-notice に、公式に結びつけられる same の組は作れなかった：archive は 12-02 の 1 回分、`notam/military.json` の履歴は 11-29 からで、公式の発表と告知の両方がそろう演習が今のデータに無い。same は notice-twin（掲示板の告知のまとめ）に限られる。D2 の再現率はしばらく notice-twin で見るのがよい。
- 今の掲示板（board.json の履歴、11-29〜）が結んだ組は 12 組で、すべて「中国軍の東シナ海の空中哨戒」と米軍・韓国軍の NOTAM（P5866〜P5874、D3623、E4077 ほか）。どれも別の活動（different）。うち 5 組をこの組に入れた。

## 作り方
- 原文はすべて 2部が取得して読んだ（2026-12-03、1 秒に 1 回まで、ボット対策の頁は取得しない）。取得できなかった 20 件は、同じ出来事の別の記事で補えたもの（金龍、ADMM-Plus）は補い、題名で決まる項目だけ採点するもの（`"*"`）と disputed に分けた。
- モデルの答え・dates.py・merge・phase は正解を作るのに使っていない（答えは比べるためだけに残した）。

## 未解決
- 本文を取得できない 8 件（USNI 3、The Diplomat 2、France24 2、navy.mil 1）と、関係の有無を決められない 2 件（ASEAN の記事の末尾の比仏の活動、Guardian のポーランドの記事）。
- 統幕の報道発表の一覧の頁はボット対策で読めないので、統幕の PDF は observatory-data にある url（艦艇の動向）から選んだ。共同訓練の発表は 4 件しかない。
- event-notice の same の組（公式の発表と海事局の告知の対応）は、告知の履歴がたまってから足す。

## 採点と基準（3部、Q4）
- `python -m exercises.quality_eval`：残っている答え（`answer`）を今の規則（extract.period・not_an_exercise・plausible_name、regions.from_place、merge.event_from・phase、board.event_takes・same_group）で処理し直して D1・D2 を出す。モデルは回さない。`status` は公表日の phase（now→ongoing、next→planned、done→completed）。
- `baseline.json` より 1 項目でも下がると `tests/test_exercises_golden.py` が落ちる。上がったとき・事実が変わったときは `--write-baseline`。
- pairs.jsonl の告知に `country`（発出元の国：海事局→CN、RJJJ→JP、RKRR・GICOMS→KR、RCAA→TW、RPHI→PH）を足した。掲示板の「参加国の告知」の規則が読む。
- `areas.jsonl`：本文に「BOUNDED BY」の区域が複数あるのに点で出た告知（LYG153/2026・LN432/2026・LN435/2026、点検 #222 の E3）。告知の原文（公的な航行警報）と、区域ごとの頂点の数。`notam/military-text.test.mjs` が読む。

## 未解決（3部、Q4）
- D2 の再現率は、event-notice の same が 0 件のため、掲示板の「参加国の告知だけを結ぶ」規則が正しい告知まで落としていないかを測れていない（今の 1.00 は notice-twin の 21 組だけの値）。公式の発表と告知の対応がそろったら same の組を足す。
- 大埕湾の「Nov 1 to 16」は衛星画像の期間で、演習の期間ではない（正解は終わり null）。dateText の言葉だけでは演習の期間と区別できないので、規則では直していない（end の誤り 5 件のまま）。
- 関係の有無の残り（論評・場所も時もない部隊の訓練・配備・兵器の試験・家電の技能競技会）はモデルの判断で、規則では直していない。#94（防衛 AI の記事）に #93 の答えが写った原因は、本文が無いので確かめられていない。

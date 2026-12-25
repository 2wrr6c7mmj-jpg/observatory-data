# このリポジトリで作業するときの決まり

世界情勢観測の公開データを集めて解析し、`docs/` を GitHub Pages で配信する。公開リポジトリなので Actions は無料で、重い処理はここで行う。

## 試験
- 全試験：`python -m unittest discover -s tests -t .`。CI（`test.yml`）は、numpy 無しで全試験 → `python -m sat.fixed_registry check` → numpy・pillow を入れて全試験（`OBS_REQUIRE_SAT_DEPS=1`）→ `node --test notam/*.test.mjs` の順に回す。numpy 無しでも通るように書く。
- 試験を別の試験クラスの直前に足すときは、そのクラスの `@unittest.skipUnless(np …)` の上に入れる。
- 作業の前に main で全試験を一度回す。公開済みのデータを種に使う試験（`tests/sat_zjg_golden.py` など）は、コードを変えなくても落ちることがある。
- 毎日書き換わる公開データに完全一致を求める試験を書かない。試験 1 本の失敗で、試験を前に置く収集がすべて止まる（2026-11-27 に約 18 時間）。

## 定期実行（`.github/workflows`）
- main に書き込むワークフローは自分のディレクトリだけを書き、push は `tools/push_retry.sh` で行う。
- `GITHUB_TOKEN` による push や起動は、次のワークフローの `push`・`workflow_run` を起動しない。後続を動かすときは明示的に dispatch する（jso-update・notam-military が proto.yml を起こす形）。
- `workflow_dispatch` は main にあるワークフローだけ。枝での確かめは `probe/*` への push で行う。
- GitHub の定期実行は遅れたり抜けたりする。sat-ships の cron は 14:17 JST だが、実際は 21〜24 時 JST ごろに動く。
- 起動（ワークフロー・cron・dispatch・workflow_run・書き込み先）を足す・変えるときは、4 リポジトリの起動関係の正本 `ops/triggers.yml` を直し、`python -m tools.triggers render` で生成物を作り直して `python -m tools.triggers check` を通す。他のリポジトリの起動は、先に正本の PR（`state: planned`）をマージする。照合は test.yml だけで回す（収集の前段に入れない）。今ある違反は正本の `known:` に理由と期限（until）を書く。期限を過ぎて 7 日は警告、その後は誤り。期限を延ばすときは正本の until を直す。
- ワークフローを足したら監視に入れる：正本のノードに `monitor: {health: ...}` を書き、`render` が `analysis/health_workflows.json`（`analysis/health.py` の監視表）を作る。監視しないときは `monitor: {none: 理由}`。`docs/data/health.json` が 12 時間より古ければ、監視そのものが止まっている。
- 失敗の読み方：ジョブの steps で落ちた段を見る。試験なら check-run の注釈（`::error`）、衛星の数えなら `docs/data/sat/status.json` の `last_run`。

## 収集とデータ
- 分析には根拠と確度を付ける。1 つのデータだけで結論を出さず、別の源と突き合わせる。
- 「〜とは限らない」などの保身的な付け足しを、データの説明にも画面の文にも書かない。
- 収集器の名乗り（User-Agent）・コミット・文書に、運営者の身元や連絡先を入れない。鍵を読まない・出さない。
- データごとの定義と限界は各 `meta.json` に書く。

## 衛星（`sat/`）
- 数える対象は 50 m 以上の水上艦。軍の桟橋・岸壁に見えた船は、艦種で割り引かず軍艦として全部数える。
- 軍艦の着く岸壁の切り分けは、高解像度の過去の画像を目視の答えより優先する。
- 港の設定は `sat/sites.json` に一本化する。
- CDSE（Sentinel Hub）の枠は港が最優先で、外洋は減らしてよい。月の上限はワークフローの `BUDGET_MONTH` と各 `*_CAP` に書く。月が違えば要求の前に止まる。上限を上げるときは所有者の了解を取る。
- 札の母集団は est-2 の片（`quay_est2/<港>.json`）で、毎日の実行が保存済みの片から作り直す。区分（`sat/berth_class/`）を変えた PR の時点の隻数は、次の毎日の実行の後の数と違う。
- 区分を変えると、以前の決定を固定している試験が落ちる。事実が変わったのなら試験を直す。
- 評価に効く変更：`python -m sat.eval_presence` → `python -m sat.eval_presence --snapshot` → 全試験。
- 艦種の重み（`ship_classes.json`）を見直すときは、版名（例：est-1b-YYYYMM）を付けて別の PR にする。
- 生データ（npz）は main に入れない。Esri の画像は目で見るだけで、保存・公開しない。

## Cyber-Watch（`cyber/`）
- 取り込みは `cyber-update.yml`（1 日 3 回）。`python -m cyber.update kev`（悪用が確認された弱点）→ `python -m cyber.update attack`（ATT&CK の版が変わった時だけ。MISP の国も）→ `python -m cyber.build`（`docs/data/cyber/`）→ 公開。源ごとに独立し、壊れた源は今の写しを残す。`checked.json` は源ごとの最後に読めた日。
- **マルウェアとソフトは「何系か」の一言だけ。** 説明文・使い方・通信先・解説へのリンクを、`cyber/source/` にも公開データにも入れない（所有者の決定、2026-12-23）。手口は「どう近づき、どう入り、中で何をしたか」まで詳しく書いてよい（所有者、2026-12-24「手口はなるべく詳しいと嬉しい」）。まねのできる手順（コマンド・設定・脆弱性の突き方）は書かない。
- **画面はデータベース型**（所有者の決定、2026-12-24。星図はやめた）：事件・集団・標的・マルウェアの頁を互いにたどる。前提は「誰が・誰に・手口・何をしたか」が一目で分かること。言葉は、道具→「マルウェア・ソフト」、弱点→「脆弱性」。
- 最初の画面は、日本の近くを中心にした斜めの地図（所有者の了承、2026-12-25）。攻撃した側の国から標的の国へ、事件 1 件を 1 本の線で描く。線も札も自分からは動かさず、地図が動くのは触った時だけ（所有者の指示、同日）。陸の材料 `cybersite/js/world.mjs` は `cyber/tools/world.py` が作る。標的に新しい国の名前が出たら `cybersite/js/places.mjs` に位置を足す（無ければ線が引かれない）。
- 事件の一覧 `docs/data/cyber/events.json` は `cyber/build.py` の `stories()` が作る。事件の番号は元の行の時期・国・標的・種類・URL から決まる（`event_id`）ので、`events.json`・`recent.json` のその 5 欄を直すと番号が変わり、頁の住所も変わる。直した時は `stories.json` の鍵も付け替える（`tests/test_cyber.py` が見る）。
- `stories.json` は事件ごとの見出し（`title` 35 字まで、集団の名前は入れない）・手口（`how`）・被害（`result`）・被害先（`names`）。元に無いことは空にする。`deep.json` は大きな事件と主な集団の詳しい頁（出典 2 つ以上。`event` で元の事件に結ぶ。無ければ新しい事件として載る）。
- 日本の身代金型の被害は `ransom.json`（所有者の了承、2026-12-25）。犯人側の主張（`claim`）と、被害側が認めたこと（`confirmed`）を分け、主張の数字を `result` に入れない。元の事件と集め方が違うので、「変化」と入口の割合には混ぜない（画面の `shifts`・`entries`）。`stats` は警察庁の半期ごとの資料の数。
- 事件の入口は `entries.json`（番号 → `mail`・`hole`・`supply`・`login`・`trap`・`other`）。手口の文から読めるものだけに付け、複数あれば最初に使われたもの。
- 集団がどの組織の下にいるとみられているかは `org.json`（画面の「背後の組織」）。集団ごとに誰の評価かと出典を必ず付ける。疑いの段階なら、そう書く。
- 新しい事件を週 1 回足す手順は `cyber/WEEKLY.md`。
- 分野と種類の呼び方は画面の側（`cybersite/js/model.mjs` の `field`・`deed`）でそろえる。「変化」は 2016〜2024 年を 3 年ごとに比べた数から出す。
- 「未記入」の警告は、新しい集団・マルウェア・作戦の日本語や、事件の見出しがまだ無い知らせ。画面には「準備中」「未分類」で出ている。`profiles.json`・`tool_types.json`・`campaigns.json`・`stories.json` に足す。
- 2025 年以降の事件は `recent.json` に 1 件ずつ足す。発表元とリンクは必須、報道経由は「（報道）」、`added` は足した日。探索だけの記録を侵入と書かない。個別に検索した集団は、見つからなくても `searched` に足す。ATT&CK に無い集団は `extra.json`。
- 画面は `cybersite/`（Cloudflare Pages の cyber-watch-map、`cyber-site.yml`。main への push で公開）。データは画面が GitHub Pages から直接読む。公開の前の見本は `node cyber/tools/preview.mjs <出す先>`。集団の住所（`#g=<名前>`）を変えない。
- 日本が標的の事件は、被害先の名前（`victim`）と何が起きたか（`detail`）を書く（所有者の指示、2026-12-24「具体的な被害対象」）。2025 年以降と名前の分かる事件は `recent.json`、`events.json` の事件は `japan.json` に日付と URL で結ぶ。名前は、被害側か当局の公表か、報道にあるものだけ。標的に挙がっただけの名前は、侵入の有無が分からないことを書く。
- 各国の公的な部隊は `units.json`（攻撃集団には混ぜない）。`by` に「誰の公表か・誰の評価か」を必ず書き、ほかの政府による名指しは `claims` に「○○政府の主張」として入れる。`groups` は、その政府が同じ組織と評価した集団だけ。国の評価が割れる集団の根拠は `extra.json` の `basis`。見方が割れる集団は国を空にする（Strider は米国説と同盟国説がある）。
- `events.json` は EuRepoC 1.3（CC BY-NC 4.0）から作った写し。非営利の条件がかかる。

## 北朝鮮の発射記録（`nk/`）
- 取り込みは `nk-update.yml`。時計（`tools/site_clock.sh`）が 1 時間ごとに起動し、cron は予備（10:41・18:41・02:41 JST）。流れ：`python -m nk.update mod`（防衛省の新しい発表だけ → `nk/source/releases.jsonl`）→ `python -m nk.update cns`（nk-missile-tests の先頭のコミットが変わった時だけ → `nk/source/cns.json`）→ `python -m nk.build`（`docs/data/nk/`）→ 公開。
- 前段の門は `tests.test_nk_*` だけ。この試験に、取り込みで変わる中身への完全一致や、`cns.json` の鍵が表にあることの確かめを書かない。
- 「nk-update unknown key」の失敗は、公開が済んだ後の知らせ。弾種の鍵は `nk/specs.json`、地点の鍵は `nk/sites.json` と `nksite/geo/sites.json` に足す。次の回で埋まる。
- 韓国軍だけが発表した弾道ミサイルの発射は `nk/source/jcs.json` に 1 行足す（出典 2 つ以上、「数発」は `shots` を null、弾種の名前は書かない。巡航ミサイルと放射砲は入れない）。足したら `python -m nk.build`。防衛省か CNS に同じ発射が載れば自動でそちらを使い、使わなかった行は `status.json` の `jcs_unused` に出る（消してよい）。`nk-update jcs` の警告は同じ日に別の回がある知らせ（同じ発射なら手の行を消す）、失敗は表の誤り（公開済み。その行だけ飛ばした）。
- 出来事との突き合わせ（`nk/signs.py` → `docs/data/nk/signs2.json`）の材料は `nk/source/signs/`。演習・党の会議・最高人民会議・閲兵式が終わったら、始まりと終わりの日がそろった物を行に足し、そろわない物は `missing.json` に書く。試験場の画像の報告（`imagery.json`）は CSIS Beyond Parallel の記事で、発射日を見ずに区分（change・quiet・other）を付けて足し、`checked` を記事の一覧を見た日にする。発射の後を受けた記事と解説は `counted: false`。窓・期間・判定の決まりは結果を見て動かさない。比べ方は第 2 版（発射の束を前後 30 日で動かす。定義は `docs/data/nk/meta.json` の `signs`）。`signs.json` は第 1 版の最後の結果で、書き換えない。見つける力（`power`）は、発射日・出来事の日付・決まりの印（`stamp`）が変わった時だけ計算する。計算の仕方を変えたら `VERSION` を上げる。材料の確かめは `tests/test_nk_signs_source.py`（取り込みの前段には入れない）。
- 止めるときはリポジトリの変数 `NK_UPDATE` を `off` にする。
- 「傾向と分析」の画面は、問いと答えの行だけを見せ、図・表・数え方はその下に畳む。文はニュースの記事のような普通の日本語で書く（「窓」「束」「母数」「差は見えない」のような、作る側の言葉を出さない）。地図とミサイルの画面も同じ（「弾種」「諸元」「割れ」「記載なし」を出さない）。ミサイルの説明（`nk/specs.json` の `notes`）も画面に出るので、作業の控えを書かない。スマホの地図は、1 本指でページを送り 2 本指で地図を動かす（`nk.css` の `touch-action`。`none` に戻すと、地図の上でページが動かなくなる）。ミサイルの画面は、1 列になる幅（1180px 以下。`app.mjs` の `ONECOL` と `nk.css` をそろえる）では、押した行のすぐ下に説明を開く。
- 画面の公開（`nk-site.yml`）は、`nk/tools/site_pack.mjs` が `js/`・`css/` を中身で決まる名前に写し、公開中の版のファイルを抱えて 2 段で出す（切り替えの途中で版が混ざると画面が止まるため）。段の間の待ちを外さない。`js-*`・`css-*` に長いキャッシュを付けない（無いパスは `index.html` が 200 で返る）。公開中の版が読めずに組み立てで止まったら、`nk-site.yml` を手動で起動し `skip_live` を入れて 1 段で出す。`nk/tools/site_pack.mjs` だけの変更では公開が動かないので、手動で起動する。戻す時は画面の PR だけを戻す（この仕組みごと戻すと、切り替えの間に画面が止まる）。
- 失敗の読み方（check-run の注釈の題）：`nk-update blocked`＝robots.txt・ボット対策のページ（回り込まない）、`nk-update index`＝防衛省の一覧が読めない・作りが変わった（`nk/mod_collect.py` の見出しの形を見る）、`nk-update cns`＝nk-missile-tests が壊れている・欄が変わった・行か値が 8 割未満に減った（防衛省の分は公開済み）、`nk-update unread`＝一覧に見出しの形が読めない発表がある（公開済み。同じく `nk/mod_collect.py`）、`nk-update signs`＝出来事の表の形が悪い（公開済み。`signs2.json` だけ前のまま）。どれも今の写しは変わらない。

## 波浪予報（`waves/`）
- `waves.yml`（1 日 1 回、03:33 JST）が NOAA の GFS-Wave から東アジアを切り出し、`docs/data/waves/forecast.json` を差し替える。欠けや異常があれば書かずに失敗し、前の予報が残る。定義と形は `meta.json`。止めるときはリポジトリの変数 `WAVES` を `off` にする。
- 履歴が太るので、1 日 1 回・0.5 度・0.1 m 刻みより細かくしない（1 回 約 190 KB）。

## 見積もり（`estimates/`）
- 読んだ人が「何が変わり、なぜできて、何を意味するか」を持ち帰れるように書く（所有者の指示、2026-12-23：「〜日まで出てこない、なんて知っても仕方ない」）。
- 過去と比べて変化がある群だけ、1 件を `estimates/items/<id>.json` に第 2 版（`schema: 2`）で書く。戻って休養中など変化の無い群は書かない（画面の「艦の所在」に自動で出る）。欄と判定の規則は `docs/data/estimates/meta.json`。形は `python -m estimates.judge check --base origin/main` が確かめる。
- 中身：分かったこと（`finding`：`headline`・`changed`・`how`・`means`）、次に見るもの（`indicators`）、次に起こりうる動き（`coas`）。`headline` と行動の文を「出ない」「戻らない」「公表なし」で終えない（CI が落とす）。
- `coas` には起きれば意味のある動きだけを書く（`likely`＝その中で最も起きやすいもの、`dangerous`＝影響が最も大きいもの）。`p` は低くてよい。起きなかったことも点数に入る。`no_transit` の判定条件は使わない。
- `changed` は前の例の日数・件数と並べて書く。`how` は公表で確かめた事実（補給艦の往復の日付など）で書く。
- 週 1 回、全体の評価を `estimates/weekly/<書いた日>.json` に書く（形は `estimates/v2.py`）。件数は同じ期間どうしで比べる。
- 書く前に統幕の最新の公表まで読む（`data_cutoff`）。すでに決着した行動は書かず、次の行動を書く。
- 先に基準率を数える（`docs/data/jso/passages.json`・`round_trips.csv`、`docs/data/estimates/tracks.json` の `base_rates`）。確率 `p` は基準率から始め、動かしたら「何で・どちらへ」を `reasoning` に書く。
- 危険側にも `p` を付ける。例数を数えてから書く。その艦・その海域の具体の行動で書く。
- 行動は、統幕の公表か衛星の数で確かめられる形で書く（「戻る」ではなく「○○海峡を北上する公表が出る」）。同じ出来事の表と裏を両方書くときは、判定条件は片方だけに付ける。
- 判定条件の始まり（`from`）は書いた日の翌日にし、その日のうちに main に入れる。登録が `from` 以降にずれると、その行動は判定不能になる。
- 根拠ごとに情報源の評価（`rating`、A〜F と 1〜6）を付ける。統幕の公表は A2。`confidence` は根拠の強さ（例数・出典の質）だけを表し、起きやすさは `p` で表す。
- 文は短く言い切る。意図は書かず、行動と能力を書く。
- 同じ群の判定待ちの件は `supersedes`（id か id の配列）で置き換える。main にある件と台帳（`ledger.json`）は書き換えない。

## 報道のまとめ（`briefing/`）
- 手順・選び方・調声は `briefing/EDITOR.md` に従う。
- 毎朝 06:00（日本時間）に公開する。重みは 中国 → 台湾 → 北朝鮮 → ロシア（ウクライナ情勢を除く）→ その他。
- 重み 1〜4 の部隊の動き・警報は 1 源でも採る。国営・党系だけの記事は 2 源になるまで待つ。
- 質を件数より先にする：変化があり、軍事的な意味のある出来事だけを採る。目安は 5〜6 件（所有者の指示、2026-12-23）。
- 最大 8 件・120 秒。声は VOICEVOX のもち子さん。

## Git
- force push・rebase・履歴の書き換えをしない。取り込みは merge コミット。
- ブランチや公開物の削除、有料の登録、公開範囲の拡大は、所有者の了解を取ってから。
- PR は CI が成功してからマージする。毎日の実行が `docs/data/` を書き換えるので、衝突したら main を取り込んで作り直す。

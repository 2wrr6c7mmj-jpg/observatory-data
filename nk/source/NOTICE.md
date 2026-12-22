# nk/source の出典と利用条件

## cns.json

- 記録の出典：CNS North Korea Missile Test Database（James Martin Center for Nonproliferation Studies が Nuclear Threat Initiative のために作成）
  https://www.nti.org/analysis/articles/cns-north-korea-missile-test-database/
- 整理の元：nk-missile-tests（草薙昭彦）
  https://github.com/nagix/nk-missile-tests
  Apache License 2.0。全文は `LICENSE.nk-missile-tests.txt`（元の `LICENSE` と同じもの）。
  日本時間の時刻・方位・日本語の名前は、この整理による。
- 写した欄：`data/test.ja.json` の発ごとの日付・時刻・連番・弾種の鍵・発射地点の鍵・落下の海域・最高高度・飛距離・方位・成否と、`data/missile.ja.json` の弾種の名前・区分・軌道の型。数値と名前だけを写す。説明の文（`description`）は写さない。
- 変えた所：
  - 欄の名前（`time` → `time_jst`、`apogee` → `apogee_km`、`distance` → `range_km`、`bearing` → `bearing_deg`。弾種の名前・区分・軌道の型は発ごとの行に `missile_name`・`missile_type`・`maneuver` として入れる）
  - 時刻の形（`16:04 (JST)` → `16:04`）
  - 不明の書き方（`unknown` → `null`）と数値の型（文字列 → 数）
  - 並び（日付・時刻・連番の順）
- 元のコミット：`cns.json` の `source.commit` と、その日時 `source.committed`。
- 作り直し：`python -m nk.update cns <data の場所> --commit <コミット> --committed <日時>`（写す部品は `nk/cns_import.py`）。定期の取り込み（`.github/workflows/nk-update.yml`）が、元の先頭のコミットが変わった時だけ回す。

## releases.jsonl

- 防衛省・内閣官房「北朝鮮のミサイル等関連情報」の発表の写し。1 行に 1 本（html は取ったままの本文、pdf は取り出した本文）。出典は各行の `url`。
  https://www.mod.go.jp/j/surround/northKorea/index.html

## mod_types.json

- 防衛省「北朝鮮による核実験・弾道ミサイル等発射事案」（令和8年12月）の、2019 年以降の弾種の欄の書き写し。`text` が原文、`class`・`key` はこのリポジトリの区分と弾種の鍵。
  https://www.mod.go.jp/j/surround/pdf/dprk_bm_a.pdf

## signs/

- 発射の前後にあった出来事の表。発射の記録は見ずに作った。行ごとの出典は `source_url`、日付の決め方は `basis`。写したのは日付と名前だけ。
- 行に入れるのは、始まりと終わりの両方の日が決まる物だけ。片方しか決まらない物は `missing.json` に、分かっている端と理由を書く。
- 使い方は `nk/signs.py`、定義は `docs/data/nk/meta.json` の `signs`。

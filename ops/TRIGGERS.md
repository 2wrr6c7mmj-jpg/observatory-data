# 起動関係の図（生成物）

`ops/triggers.yml`（正本）から `python -m tools.triggers render` が作る。手で直さない。正本を直して作り直す。
時刻はすべて UTC。bot = GITHUB_TOKEN（その起動・push の完了では workflow_run・push の起動が起きない）。

## 図（起動の辺。probe と手動だけのものは除く）

```mermaid
flowchart LR
  subgraph observatory_data["observatory-data"]
    od_site_clock["od/site-clock"]
    od_site_upkeep["od/site-upkeep"]
    od_jso_update["od/jso-update"]
    od_nk_update["od/nk-update"]
    od_notam_military["od/notam-military"]
    od_collect["od/collect"]
    od_jcg_senkaku["od/jcg-senkaku"]
    od_pla_tracker["od/pla-tracker"]
    od_proto["od/proto"]
    od_estimates["od/estimates"]
    od_health["od/health"]
    od_exercises["od/exercises"]
    od_ew2_collect["od/ew2-collect"]
    od_ew["od/ew"]
    od_sat_ships["od/sat-ships"]
    od_ocean_monitor["od/ocean-monitor"]
    od_ocean_gfw["od/ocean-gfw"]
    od_ais_eval["od/ais-eval"]
    od_briefing_publish["od/briefing-publish"]
    od_translate["od/translate"]
  end
  subgraph notam_collector["notam-collector"]
    nc_collect_clock["nc/collect-clock"]
    nc_collect["nc/collect"]
    nc_hydropac_mirror["nc/hydropac-mirror"]
    nc_quality["nc/quality"]
    nc_history_navwarn["nc/history-navwarn"]
  end
  subgraph notam_auto_update["notam-auto-update"]
    nw_publish_timer["nw/publish-timer"]
    nw_publish["nw/publish"]
  end
  subgraph observatory_watch["observatory-watch"]
    ow_api_maintenance["ow/api-maintenance"]
    ow_api_translations["ow/api-translations"]
  end
  subgraph external["external"]
    claude_briefing["claude/briefing"]
    claude_notam_watch_watch["claude/notam-watch-watch"]
  end
  od_site_clock -->|dispatch bot| od_jso_update
  od_site_clock -->|dispatch bot| od_nk_update
  od_site_clock -->|dispatch bot| od_notam_military
  od_site_clock -->|dispatch bot| od_exercises
  od_site_clock -->|dispatch bot| od_site_clock
  od_site_clock ==>|呼ぶ| ow_api_maintenance
  od_site_clock ==>|呼ぶ| ow_api_translations
  od_site_upkeep ==>|呼ぶ| ow_api_maintenance
  od_jso_update -->|dispatch bot| od_proto
  od_jso_update -->|dispatch bot| od_estimates
  od_notam_military -->|dispatch bot| od_proto
  od_collect -.->|wr owner_only| od_proto
  od_jcg_senkaku -.->|wr owner_only| od_proto
  od_jso_update -.->|wr owner_only| od_proto
  od_jso_update -.->|push human_only| od_proto
  od_notam_military -.->|push human_only| od_proto
  od_collect -.->|push human_only| od_proto
  od_collect -.->|wr owner_only| od_health
  od_jcg_senkaku -.->|wr owner_only| od_health
  od_sat_ships -.->|wr owner_only| od_health
  od_pla_tracker -.->|wr owner_only| od_health
  od_proto -.->|wr owner_only| od_health
  od_ocean_monitor -.->|wr owner_only| od_health
  od_translate -.->|wr owner_only| od_exercises
  od_health -.->|wr owner_only| od_exercises
  od_pla_tracker -.->|wr owner_only| od_exercises
  od_sat_ships -.->|wr owner_only| od_exercises
  od_jcg_senkaku -.->|wr owner_only| od_exercises
  od_ocean_gfw -.->|wr owner_only| od_exercises
  od_site_clock -.->|wr owner_only| od_exercises
  od_collect -.->|wr owner_only| od_exercises
  od_ew2_collect -.->|wr owner_only| od_ew
  od_collect -.->|wr owner_only| od_ew
  od_pla_tracker -.->|wr owner_only| od_ew
  od_jcg_senkaku -.->|wr owner_only| od_ew
  od_jso_update -.->|wr owner_only| od_ew
  od_exercises -.->|wr owner_only| od_ew
  od_ew2_collect -.->|push human_only| od_ew
  od_sat_ships -->|dispatch bot| od_estimates
  od_ocean_monitor -.->|wr| od_ais_eval
  nc_collect_clock -->|dispatch bot| nc_collect
  nc_collect_clock -->|dispatch bot| nc_hydropac_mirror
  nc_collect_clock -->|dispatch bot| nc_collect_clock
  nc_collect_clock -->|dispatch bot 予定| nc_quality
  nc_collect -->|dispatch bot| nc_collect_clock
  nc_history_navwarn -->|dispatch bot| nc_history_navwarn
  nw_publish_timer -->|dispatch worker-key| nw_publish
  claude_briefing -->|dispatch owner| od_briefing_publish
  claude_notam_watch_watch -->|dispatch owner| nw_publish
```

## observatory-data

| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| od/site-clock | `site-clock.yml`<br>Site clock | dispatch [main]<br>schedule `41 */3 * * *` [fallback] | od/site-clock（GITHUB_TOKEN） | od/jso-update（dispatch・GITHUB_TOKEN）<br>od/nk-update（dispatch・GITHUB_TOKEN）<br>od/notam-military（dispatch・GITHUB_TOKEN）<br>od/exercises（dispatch・GITHUB_TOKEN）<br>od/site-clock（dispatch・GITHUB_TOKEN）<br>od/exercises（wr）<br>ow/api-maintenance（呼ぶ）<br>ow/api-translations（呼ぶ） | site-clock<br>355 分 | https://observatory-watch.pages.dev/api/status<br>https://observatory-watch.pages.dev/api/feeds<br>https://observatory-watch.pages.dev/api/maintenance<br>https://observatory-watch.pages.dev/api/maintenance/translations<br>od:docs/data/notam/meta.json<br>od:docs/data/exercises/status.json | docs/data/translations/ | health.py（workflow_dispatch・schedule） | tests.test_translate_headlines |
| od/site-upkeep | `site-upkeep.yml`<br>Site upkeep clock | schedule `7 1-23/3 * * *`<br>dispatch | — | ow/api-maintenance（呼ぶ） | site-upkeep-clock<br>15 分 | https://observatory-watch.pages.dev/api/maintenance | — | health.py（schedule） | — |
| od/jso-update | `jso-update.yml`<br>Collect JSO transits | push（branches `probe/jso-update`）<br>schedule `17 3,12 * * *` [fallback]<br>dispatch [main] | od/site-clock（GITHUB_TOKEN） | od/proto（dispatch・GITHUB_TOKEN）<br>od/estimates（dispatch・GITHUB_TOKEN）<br>od/proto（wr）<br>od/proto（push）<br>od/ew（wr） | collect<br>20 分 | https://www.mod.go.jp/js/ | jso/source/updates.jsonl<br>docs/data/jso/ | health.py（workflow_dispatch） | unittest discover |
| od/nk-update | `nk-update.yml`<br>Collect NK launches | push（branches `probe/nk-update`）<br>schedule `41 1,9,17 * * *` [fallback]<br>dispatch [main] | od/site-clock（GITHUB_TOKEN） | — | nk-update<br>15 分 | https://www.mod.go.jp/j/<br>https://github.com/nagix/nk-missile-tests | nk/source/<br>docs/data/nk/ | health.py（workflow_dispatch・schedule） | tests.test_nk_build<br>tests.test_nk_collect<br>tests.test_nk_mod_parse<br>tests.test_nk_schema<br>tests.test_nk_sites<br>tests.test_nk_specs<br>tests.test_nk_update<br>tests.test_nk_signs |
| od/cyber-update | `cyber-update.yml`<br>Collect cyber catalogues | push（branches `probe/cyber-update`）<br>schedule `27 3,11,19 * * *` [main]<br>dispatch | — | — | cyber-update<br>15 分 | https://github.com/cisagov/kev-data<br>https://github.com/mitre-attack/attack-stix-data<br>https://github.com/MISP/misp-galaxy | cyber/source/<br>docs/data/cyber/ | health.py（workflow_dispatch・schedule） | tests.test_cyber |
| od/notam-military | `notam-military.yml`<br>NOTAM military notices (East Asia) | schedule `50 1-23/2 * * *` [main]<br>dispatch | od/site-clock（GITHUB_TOKEN） | od/proto（dispatch・GITHUB_TOKEN）<br>od/proto（push） | notam-military<br>15 分 | https://notam-watch.pages.dev/data/manifest.json<br>https://ll.thespacedevs.com/<br>https://raw.githubusercontent.com/2wrr6c7mmj-jpg/notam-collector/data/public/api/nms-pacific.json | docs/data/notam/<br>docs/data/launches/notices.json<br>docs/data/launches/events.json<br>docs/data/launches/zones.json<br>docs/data/launches/ll2.json | health.py（workflow_dispatch・schedule） | notam/*.test.mjs<br>tests.test_launch_zones<br>tests.test_falls<br>tests.test_launches<br>tests.test_ll2 |
| od/collect | `collect.yml`<br>Collect public data | schedule `23 1 * * *`<br>dispatch | — | od/proto（wr）<br>od/proto（push）<br>od/health（wr）<br>od/exercises（wr）<br>od/ew（wr） | collect<br>120 分 | https://www.mnd.gov.tw/ | docs/data/taiwan-mnd/<br>docs/data/jso/ | health.py（schedule） | notam/*.test.mjs<br>unittest discover |
| od/jcg-senkaku | `jcg-senkaku.yml`<br>Collect JCG Senkaku | push（branches `probe/jcg-senkaku`）<br>schedule `43 3 * * *`<br>dispatch | — | od/proto（wr）<br>od/health（wr）<br>od/exercises（wr）<br>od/ew（wr） | collect-jcg-senkaku<br>60 分 | https://www.kaiho.mlit.go.jp/ | docs/data/jcg-senkaku/ | health.py（schedule） | unittest discover |
| od/waves | `waves.yml`<br>Collect wave forecast | schedule `33 18 * * *`<br>dispatch | — | — | waves<br>15 分 | https://noaa-gfs-bdp-pds.s3.amazonaws.com/ | docs/data/waves/ | health.py（schedule・workflow_dispatch） | tests.test_waves |
| od/pla-tracker | `pla-tracker.yml`<br>Collect PLA Activity Tracker | push（branches `probe/pla-tracker`）<br>schedule `37 6 * * *`<br>dispatch | — | od/health（wr）<br>od/exercises（wr）<br>od/ew（wr） | collect-pla-tracker<br>15 分 | https://pla-tracker.skyfaring.net/ | docs/data/pla-tracker/ | health.py（schedule） | unittest discover |
| od/proto | `proto.yml`<br>Build analysis prototypes | workflow_run［Collect public data・Collect JCG Senkaku・Collect JSO transits］（main） [owner_only]<br>push（branches `main`、paths `docs/data/jso/**`・`docs/data/launches/**`） [human_only]<br>dispatch | od/jso-update（GITHUB_TOKEN）<br>od/notam-military（GITHUB_TOKEN） | od/health（wr） | proto<br>15 分 | od:docs/data/ | docs/proto/data/ | health.py（workflow_dispatch・workflow_run） | unittest discover |
| od/estimates | `estimates.yml`<br>Judge estimates | dispatch [main]<br>push（branches `main`・`probe/estimates`、paths `estimates/**`・`.github/workflows/estimates.yml`） [human_only]<br>schedule `43 15 * * *` [fallback] | od/jso-update（GITHUB_TOKEN）<br>od/sat-ships（GITHUB_TOKEN） | — | estimates<br>10 分 | od:docs/data/jso/<br>od:docs/data/sat/<br>od:docs/data/exercises/<br>od:docs/data/transits/events.json<br>jso/source/<br>https://2wrr6c7mmj-jpg.github.io/observatory-data/data/ | docs/data/estimates/ | health.py（workflow_dispatch・schedule） | tests.test_estimates |
| od/health | `health.yml`<br>Collection health | workflow_run［Collect public data・Collect JCG Senkaku・Sentinel-1 ship candidates・Collect PLA Activity Tracker・Build analysis prototypes・Ocean monitor］（main） [owner_only]<br>schedule `11 0,4,8,12,16,20 * * *`<br>dispatch | — | od/exercises（wr） | health<br>10 分 | GitHub の実行の記録（Actions REST、読み取り）<br>od:docs/data/ | docs/data/health.json | データ：health.json の generated_utc（12 時間より古ければ監視が止まっている） | tests.test_health |
| od/exercises | `exercises.yml`<br>Exercises | push（branches `probe/exercises*`・`probe/transits*`）<br>schedule `43 * * * *`<br>workflow_run［Translate headlines・Collection health・Collect PLA Activity Tracker・Sentinel-1 ship candidates・Collect JCG Senkaku・Ocean GFW match・Site clock・Collect public data］（branches なし） [owner_only]<br>dispatch [main] | od/site-clock（GITHUB_TOKEN） | od/ew（wr） | exercises<br>80 分 | https://observatory-watch.pages.dev/api/feeds<br>https://observatory-watch.pages.dev/data/exercises.json<br>https://www.mod.go.jp/<br>http://www.mod.gov.cn/<br>http://www.81.cn/<br>https://www.stripes.com/<br>od:docs/data/notam/<br>LLM（Qwen3-8B、ジョブの中） | docs/data/exercises/<br>docs/data/transits/<br>probe-results/transits/ | データ：health.py の exercises_h（exercises/status.json の generatedAt） | unittest discover |
| od/ew2-collect | `ew2-collect.yml`<br>Collect EW sources | schedule `23 22 * * *`<br>schedule `41 */6 * * *`<br>dispatch | — | od/ew（wr）<br>od/ew（push） | ew2-collect<br>300 分 | https://observatory-watch.pages.dev/api/feeds<br>IODA<br>GFW<br>lmalloyds<br>people.com.cn<br>jodidata<br>safe.gov.cn | docs/data/ew/src/ | health.py（schedule） | tests.test_ew2 |
| od/ew | `ew.yml`<br>Build early warning | workflow_run［Collect EW sources・Collect public data・Collect PLA Activity Tracker・Collect JCG Senkaku・Collect JSO transits・Exercises］（main） [owner_only]<br>push（branches `main`、paths `analysis/ew.py`・`analysis/links.py`・`analysis/exercises.json`・`docs/data/ew/src/**`） [human_only]<br>dispatch | — | — | ew<br>15 分 | od:docs/data/taiwan-mnd/<br>od:docs/data/pla-tracker/<br>od:docs/data/jcg-senkaku/<br>od:docs/data/jso/passages.csv<br>od:docs/data/exercises/<br>od:docs/data/ew/src/ | docs/data/ew/indicators.json<br>docs/data/ew/backtest.json | health.py（workflow_run・push・workflow_dispatch） | tests.test_ew<br>tests.test_ew2<br>tests.test_ew_links |
| od/sat-ships | `sat-ships.yml`<br>Sentinel-1 ship candidates | push（branches `probe/sat-ships`・`probe/sat-ships-*`）<br>schedule `17 5 * * *`<br>dispatch | — | od/estimates（dispatch・GITHUB_TOKEN）<br>od/health（wr）<br>od/exercises（wr） | collect-sat-ships<br>30 分 | CDSE（Sentinel Hub） | docs/data/sat/<br>branch:sat-raw/<日> | health.py（schedule） | unittest discover |
| od/sat-confirm | `sat-confirm.yml`<br>confirm-1 daily (pres-3o) | push（branches `probe/sat-confirm-*`）<br>schedule `29 7 * * *`<br>dispatch | — | — | confirm-daily<br>150 分 | CDSE（Sentinel Hub） | docs/data/sat/confirm/<br>branch:pres3-patches | health.py（schedule） | unittest discover |
| od/ocean-monitor | `ocean-monitor.yml`<br>Ocean monitor | schedule `41 19 * * *`<br>dispatch | — | od/health（wr）<br>od/ais-eval（wr） | probe-ocean-cfar<br>120 分 | CDSE（Sentinel Hub） | docs/data/ocean/monitor/<br>docs/data/ocean/usage.csv<br>docs/data/sat/chips/ocean/<br>docs/data/sat/chips/index.json | health.py（schedule） | tests.test_ocean_cfar_probe<br>tests.test_ocean_chips<br>tests.test_ocean_modes<br>tests.test_ocean_monitor<br>tests.test_sat |
| od/ocean-gfw | `ocean-gfw.yml`<br>Ocean GFW match | schedule `47 3 * * *`<br>dispatch | — | od/exercises（wr） | ocean-gfw<br>20 分 | Global Fishing Watch API<br>od:docs/data/ocean/monitor/ | docs/data/ocean/gfw/ | health.py（schedule） | tests.test_ocean_gfw_match |
| od/ais-record | `ais-record.yml`<br>AIS record | schedule `7,37 * * * *`<br>dispatch | — | — | ais-record<br>100 分 | aisstream | artifact:ais | health.py（schedule） | — |
| od/ais-eval | `ais-eval.yml`<br>AIS eval | workflow_run［Ocean monitor］（branches なし）<br>dispatch | — | — | ais-eval<br>30 分 | artifact:ais<br>od:docs/data/ocean/monitor/ | docs/data/ocean/ais_eval/ | health.py（workflow_run・workflow_dispatch） | tests.test_ocean_ais_eval |
| od/briefing-publish | `briefing-publish.yml`<br>Briefing publish | dispatch [main] | claude/briefing（owner） | — | briefing-publish<br>15 分 | https://observatory-watch.pages.dev/api/feeds | docs/data/briefing/ | health.py（workflow_dispatch） | unittest discover -p test_briefing_*.py |
| od/translate | `translate.yml`<br>Translate headlines | push（branches `probe/translate`）<br>dispatch | — | od/exercises（wr） | site-clock<br>60 分 | https://observatory-watch.pages.dev/api/feeds | docs/data/translations/ | なし：手動の予備（probe 枝への push と手動だけ）。見出しの訳は od/site-clock が 1 時間ごとに作り、その監視で見る | unittest discover |
| od/test | `test.yml`<br>Tests | pull_request<br>push（branches `main`、paths `collectors/**`・`tests/**`・`jso/**`・`notam/**`・`sat/**`・`ocean/**`・`analysis/**`・`tools/**`・`translate/**`・`exercises/**`・`briefing/**`・`.github/**`・`ops/**`・`estimates/**`・`cyber/**`） [human_only] | — | — | 20 分 | — | — | — | nk/web_tests/*.test.mjs<br>cyber/web_tests/*.test.mjs<br>notam/*.test.mjs<br>unittest discover |
| od/berth-osm-probe | `berth-osm-probe.yml`<br>PLAN berth class OSM probe | push（branches `probe/berth-osm-*`） | — | — | probe-berth-osm<br>60 分 | — | probe-raw/berth-osm/ | — | — |
| od/briefing-probe | `briefing-probe.yml`<br>Briefing probe | push（branches `probe/briefing-*`） | — | — | probe-briefing-main<br>90 分 | https://observatory-watch.pages.dev/api/feeds | — | — | unittest discover |
| od/notam-military-probe | `notam-military-probe.yml`<br>NOTAM military probe | push（branches `probe/notam-*`） | — | — | probe-notam<br>15 分 | https://notam-watch.pages.dev/data/manifest.json | probe-raw/notam/ | — | notam/*.test.mjs |
| od/nk-probe | `nk-probe.yml`<br>NK releases probe | push（branches `probe/nk-*`） | — | — | probe-nk<br>15 分 | https://www.mod.go.jp/ | nk/probe_out/ | — | — |
| od/ocean-cfar-probe | `ocean-cfar-probe.yml`<br>Ocean CFAR v1/v2 probe | push（branches `probe/ocean-cfar`・`probe/ocean-cfar*`） | — | — | probe-ocean-cfar<br>340 分 | — | docs/data/ocean/<br>probe-raw/ocean/ | — | tests.test_ocean_cfar_probe<br>tests.test_ocean_modes<br>tests.test_sat |
| od/ocean-probe | `ocean-probe.yml`<br>Ocean coverage probe | push（branches `probe/ocean-coverage`・`probe/ocean-coverage-*`） | — | — | probe-ocean-coverage-main<br>20 分 | — | — | — | tests.test_ocean_coverage |
| od/osm-mask-probe | `osm-mask-probe.yml`<br>PLAN land mask OSM probe | push（branches `probe/osm-mask-*`） | — | — | probe-osm-mask<br>30 分 | — | sat/masks/<br>probe-raw/osm-mask/ | — | — |
| od/ports-archive | `ports-archive.yml`<br>PLAN ports archive probe | push（branches `probe/ports-archive-ops3`・`probe/ports-archive-*`・`probe/ports-locate-*`・`probe/ports-backfill-*`・`probe/ports-extra-*`・`probe/ports-baseline-*`・`probe/ports-yards-*`・`probe/ports-s2ext-*`・`probe/ports-s2new-*`） | — | — | probe-ports-archive<br>330 分 | — | docs/data/sat/ports/<br>docs/data/sat/ports_usage.csv<br>probe-raw/ | — | tests.test_sat<br>tests.test_sat_baseline<br>tests.test_sat_port_archive<br>tests.test_sat_s2 |
| od/ports-prep-probe | `ports-prep-probe.yml`<br>PLAN ports prep probe (OSM only, PU 0) | push（branches `probe/ports-prep-*`） | — | — | probe-ports-prep<br>120 分 | — | sat/masks/<br>probe-raw/berth-osm/<br>probe-raw/ports-prep/ | — | — |
| od/pres3-es-probe | `pres3-es-probe.yml`<br>pres-3 Earth Search probe | push（branches `probe/pres3-es-*`） | — | — | probe-pres3-es<br>10 分 | — | — | — | — |
| od/sat-baseline | `sat-baseline.yml`<br>Sentinel-1 quay baseline probe | push（branches `probe/sat-baseline`・`probe/sat-baseline-*`） | — | — | probe-sat-baseline-main<br>40 分 | — | — | — | unittest discover |
| od/sat-raw-probe | `sat-raw-probe.yml`<br>Sentinel-1 chip keeping probe | push（branches `probe/sat-raw-*`） | — | — | probe-sat-raw-main<br>15 分 | — | — | — | unittest discover |
| od/sat-replay | `sat-replay.yml`<br>Close pairs from the past (replay probe) | push（branches `probe/sat-replay-*`） | — | — | probe-ports-archive<br>150 分 | — | docs/data/sat/close_pairs.csv<br>docs/data/sat/close_pairs/<br>docs/data/sat/replay_usage.csv<br>probe-raw/replay/ | — | tests.test_sat_close_pairs<br>tests.test_sat_replay<br>tests.test_sat_s1_recount |
| od/sat-s1-recount | `sat-s1-recount.yml`<br>Sentinel-1 recount probe (answered days) | push（branches `probe/sat-s1-recount-*`） | — | — | probe-ports-archive<br>40 分 | — | docs/data/sat/s1_recount_usage.csv<br>probe-raw/s1-recount/ | — | tests.test_sat_port_archive<br>tests.test_sat_s1_recount |
| od/sat-s2-backfill | `sat-s2-backfill.yml`<br>Sentinel-2 clear-day backfill probe | push（branches `probe/sat-s2-backfill`・`probe/sat-s2-backfill-*`） | — | — | probe-sat-s2-main<br>40 分 | — | docs/data/sat/ | — | unittest discover |
| od/sat-s2-labels | `sat-s2-labels.yml`<br>Sentinel-2 quay labels probe | push（branches `probe/sat-s2-labels`・`probe/sat-s2-labels-*`） | — | — | probe-sat-s2-labels-main<br>40 分 | — | docs/data/sat/<br>probe-raw/ | — | unittest discover |
| od/github-pages | github-pages | — | — | — | — | od:docs/ | pages:https://2wrr6c7mmj-jpg.github.io/observatory-data/ | — | — |
| od/nk-site | `nk-site.yml`<br>NK site publish | push（branches `main`、paths `nksite/**`・`nk/web_tests/**`・`.github/workflows/nk-site.yml`）<br>dispatch | — | — | nk-site-publish<br>15 分 | od:nksite/ | site:https://dprk-bm-log.pages.dev/ | なし：画面のファイルを変えた main への push と手動だけで動く公開。失敗は push の後の Actions の結果で見る。画面のデータの鮮度は od/github-pages の docs/data/nk/ で決まる | nk/web_tests/*.test.mjs |
| od/nk-screens | site | — | — | — | — | https://2wrr6c7mmj-jpg.github.io/observatory-data/data/nk/ | — | — | — |
| od/cyber-site | `cyber-site.yml`<br>Cyber site publish | push（branches `main`、paths `cybersite/**`・`cyber/web_tests/**`・`.github/workflows/cyber-site.yml`）<br>dispatch | — | — | cyber-site-publish<br>15 分 | od:cybersite/<br>https://2wrr6c7mmj-jpg.github.io/observatory-data/data/cyber/ | site:https://cyber-watch-map.pages.dev/ | なし：画面のファイルを変えた main への push と手動だけで動く公開。失敗は push の後の Actions の結果で見る。画面のデータの鮮度は od/cyber-update で見る | cyber/web_tests/*.test.mjs |
| od/cyber-screens | site | — | — | — | — | https://2wrr6c7mmj-jpg.github.io/observatory-data/data/cyber/ | — | — | — |

## notam-collector

| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| nc/collect-clock | `collect-clock.yml`<br>Collection clock | schedule `23 */3 * * *` [fallback]<br>dispatch [main] | nc/collect-clock（GITHUB_TOKEN）<br>nc/collect（GITHUB_TOKEN） | nc/collect（dispatch・GITHUB_TOKEN）<br>nc/hydropac-mirror（dispatch・GITHUB_TOKEN）<br>nc/collect-clock（dispatch・GITHUB_TOKEN）<br>nc/quality（dispatch・GITHUB_TOKEN・予定） | collect-clock<br>345 分 | nc:branch:data の最終コミット時刻<br>Actions の実行一覧 | — | なし：鎖が切れたら collect の clock ジョブ（2 時間以内）と予備の schedule が拾い直す | — |
| nc/collect | `collect.yml`<br>Collect NOTAM and navigational warnings | schedule `35 */2 * * *` [main]<br>schedule `5 * * * *` [fallback]<br>schedule `50 * * * *` [fallback]<br>dispatch | nc/collect-clock（GITHUB_TOKEN） | nc/collect-clock（dispatch・GITHUB_TOKEN） | notam-collect<br>58 分 | FAA NMS<br>各国の航行警報<br>nc:branch:data（state）<br>nc:branch:hydropac-mirror<br>台湾の射撃通報の添付 | branch:data | claude/notam-watch-watch | npm test |
| nc/hydropac-mirror | `hydropac-mirror.yml`<br>Keep a copy of the HYDROPAC list | schedule `7,27,47 * * * *`<br>dispatch | nc/collect-clock（GITHUB_TOKEN） | — | hydropac-mirror<br>10 分 | https://msi.nga.mil/ | branch:hydropac-mirror | なし：写しは予備。collect は自分の取得が失敗した時だけ使う | — |
| nc/archive | `archive.yml`<br>Archive published NOTAM Watch snapshots | schedule `41 1-23/2 * * *` [main]<br>schedule `7 0-22/2 * * *` [fallback]<br>dispatch | — | — | notam-archive<br>15 分 | https://notam-watch.pages.dev/data/manifest.json | branch:archive | なし：記録の欠けは公開に響かない。nc/quality（予定）が archive の部品を使う | tests/archive-*.test.mjs |
| nc/quality | `quality.yml`<br>Score NOTAM Watch quality | schedule `29 2 * * *` [main]<br>dispatch | nc/collect-clock（GITHUB_TOKEN・予定） | — | notam-quality<br>10 分 | https://notam-watch.pages.dev/data/manifest.json<br>https://notam-watch.pages.dev/data/<snapshot> | branch:quality（latest.json・days/・history.csv） | なし：採点は公開に響かない（失敗しても定時の公開は止まらない）。結果は quality 枝で 2部が週 1 回見る | tests/quality-*.test.mjs |
| nc/check | `check.yml`<br>Check<br>**予定**（〜2027-01-02） | pull_request<br>push（branches `main`） | — | — | 10 分 | — | — | — | npm test |
| nc/history-navwarn | `history-navwarn.yml`<br>Read past China MSA warnings into the history-navwarn branch | dispatch [main]<br>schedule `47 2-23/3 * * *` [fallback] | nc/history-navwarn（GITHUB_TOKEN） | nc/history-navwarn（dispatch・GITHUB_TOKEN） | navwarn-history<br>345 分 | https://www.msa.gov.cn/ | branch:history-navwarn | なし：一度きりの取り込み（中国海事局の過去の航行警告）。公開に響かない。人の手が要るときは定期実行が失敗して持ち主に届き、理由は history-navwarn 枝の v1/state.json に残る | tests/history-cn-msa.test.mjs |
| nc/aip-ru | `aip-ru.yml`<br>Re-read the Russian AIP for NOTAM Watch | schedule `23 4 * * *`<br>dispatch | — | — | aip-ru<br>30 分 | https://www.caica.ru/ | branch:aip-ru | なし：AIRAC（28 日）ごとの取り直し。失敗は前の版を残す | — |
| nc/similar | `similar.yml`<br>Build the similar-warnings index | schedule `29 1-23/4 * * *` [main]<br>dispatch | — | — | notam-similar<br>30 分 | branch:history-compiled<br>branch:history-navwarn<br>branch:archive | branch:similar | なし：似た過去の警告の索引。作れない日は前の索引が残り、画面は前の索引で並べる。作った時刻は similar 枝の v1/manifest.json の builtAt | tests/similar.test.mjs |

## notam-auto-update

| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| nw/publish-timer | cloudflare-cron | cron `13 1-23/2 * * *` | — | nw/publish（dispatch・worker-key） | notam-auto-update の全実行（PR の CI を含む。動いている間は公開を出さずに待つ） | — | — | — | — |
| nw/publish |  | dispatch [main] | nw/publish-timer（worker-key）<br>claude/notam-watch-watch（owner） | — | 17 分 | https://raw.githubusercontent.com/2wrr6c7mmj-jpg/notam-collector/data/public/api<br>海しる API<br>前回の公開 | site:https://notam-watch.pages.dev/data/ | claude/notam-watch-watch | — |
| nw/manual-validation |  | dispatch | — | — | 15 分 | https://notam-watch.pages.dev | — | — | — |
| nw/publish-auth-check |  | dispatch | — | — | 3 分 | — | — | — | — |
| nw/publish-size-check |  | dispatch | — | — | 5 分 | — | — | — | — |
| nw/worker-inspect |  | dispatch | — | — | 3 分 | — | — | — | — |
| nw/worker-compare |  | dispatch | — | — | 3 分 | — | — | — | — |
| nw/worker-activate |  | dispatch | — | — | 3 分 | — | — | — | — |
| nw/worker-upgrade |  | dispatch | — | — | 3 分 | — | Worker の版 | — | — |
| nw/worker-release |  | dispatch | — | — | 5 分 | — | Worker の版 | — | — |
| nw/worker-release-expired |  | dispatch | — | — | 5 分 | — | Worker の版 | — | — |
| nw/worker-release-failure |  | dispatch | — | — | 5 分 | — | Worker の版 | — | — |
| nw/worker-regression |  | pull_request（branches `main`） | — | — | 10 分 | — | — | — | — |
| nw/pr-check |  | pull_request（branches `main`） | — | — | 10 分 | — | — | — | — |
| nw/quota-review |  | push（branches `main`） | — | — | 8 分 | — | — | — | — |

## observatory-watch

| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ow/publish |  | push（branches `main`）<br>pull_request<br>dispatch | — | — | 20 分 | 両非公開リポジトリの Actions の使用分数 | site:https://observatory-watch.pages.dev/ | — | — |
| ow/share-cards | <br>**予定**（〜2027-01-15） | schedule `13 22 * * *`<br>dispatch | — | — | 8 分 | 両非公開リポジトリの Actions の使用分数<br>od:docs/data/sat/<br>od:docs/data/launches/zones.json | site:https://observatory-watch.pages.dev/ | なし：共有のリンクに出る絵の入れ替え。出なかった日は前の日の絵か共通の絵が出る | — |
| ow/screens | site | — | — | — | — | https://2wrr6c7mmj-jpg.github.io/observatory-data/data/<br>https://2wrr6c7mmj-jpg.github.io/observatory-data/data/translations/headlines-ja.json<br>同じサイトの /api/feeds・/api/naval・/api/exercises | — | — | — |
| ow/api-maintenance | pages-function | — | — | — | — | 各報道源 | D1:報道・演習・艦艇（/api/feeds・/api/exercises・/api/naval が読む） | — | — |
| ow/api-translations | pages-function | — | — | — | — | — | D1:見出しの日本語訳（japanese_texts・public_records） | — | — |
| ow/feed-timer | cloudflare-cron | — | — | — | — | — | — | — | — |

## 外の起動（リポジトリに設定が無いもの）

| ノード | ファイル・name | 起動 | 起こされる | 起こすもの | 待ち合わせ・timeout | 読む | 書く | 監視 | 試験の門 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| claude/briefing | claude-task | 05:26 JST | — | od/briefing-publish（dispatch・owner） | — | — | — | — | — |
| claude/observatory-check | claude-task | 08:48・20:48 JST | — | — | — | — | — | — | — |
| claude/notam-watch-watch | claude-task | 4 時間おき JST | — | nw/publish（dispatch・owner） | — | — | — | — | — |
| claude/self-improve | claude-task | 12:37 JST | — | — | — | — | — | — | — |

## 画面のタブと読むファイル

| タブ | 読むもの |
| --- | --- |
| ow/衛星 | od:docs/data/sat/meta.json<br>od:docs/data/sat/ship_counts.csv<br>od:docs/data/sat/quay_naval50*<br>od:docs/data/sat/s2_scenes.csv<br>od:docs/data/sat/confirm/latest.json<br>od:docs/data/ocean/monitor/*<br>od:docs/data/ocean/gfw/*<br>od:docs/data/ref/port-roster.json<br>od:docs/data/health.json |
| ow/艦艇 | od:docs/data/taiwan-mnd/daily.json<br>od:docs/data/jcg-senkaku/*<br>od:docs/data/jso/passages.json<br>od:docs/data/jso/status.json<br>od:docs/data/pla-tracker/*<br>od:docs/data/transits/events.json<br>od:docs/data/sat/ship_counts.csv<br>od:docs/data/health.json<br>od:docs/data/waves/forecast.json<br>ow:/api/naval |
| ow/区域 | od:docs/data/launches/zones.json |
| ow/報道 | ow:/api/feeds<br>od:docs/data/translations/headlines-ja.json<br>od:docs/data/briefing/latest.json<br>od:docs/data/briefing/latest.mp3<br>od:docs/data/briefing/days/* |
| ow/演習 | od:docs/data/exercises/current.json<br>od:docs/data/exercises/board.json<br>od:docs/data/exercises/events/*<br>od:docs/data/jso/context.csv<br>ow:/api/exercises |
| ow/警戒 | od:docs/data/ew/indicators.json<br>od:docs/data/ew/backtest.json |
| ow/起動演出 | od:docs/data/notam/meta.json<br>od:docs/data/health.json |
| nw/航空NOTAM | nw:/data/manifest.json<br>nw:/data/<snapshot> |
| nw/航行警告 | nw:/data/manifest.json<br>nw:/data/<snapshot> |

## 時刻の約束（timing、cron から確かめる）

| 前 | 後 | 空ける分 |
| --- | --- | --- |
| nw/publish | od/notam-military | 30 |
| nw/publish | nc/archive | 20 |
| nc/collect | nw/publish | 30 |

## concurrency group の共有

| group | ノード |
| --- | --- |
| observatory-data:collect | od/collect<br>od/jso-update |
| observatory-data:site-clock | od/site-clock<br>od/translate |
| observatory-data:probe-ocean-cfar | od/ocean-cfar-probe<br>od/ocean-monitor |
| observatory-data:probe-ports-archive | od/ports-archive<br>od/sat-replay<br>od/sat-s1-recount |

## 実行の記録での確かめ（expect、T6 で health.py が見る）

| 前 | 出来事 | 後 | 何分以内 |
| --- | --- | --- | --- |
| od/jso-update |  | od/proto | 30 |
| od/jso-update |  | od/estimates | 30 |
| od/sat-ships |  | od/estimates | 30 |
| od/notam-military |  | od/proto | 30 |
| od/jso-update |  | od/ew | 360 |
| nc/collect |  | nw/publish | 150 |
| nw/publish |  | od/notam-military | 160 |

## 今ある違反（known）

| 規則 | ノード | 理由 | 期限 |
| --- | --- | --- | --- |
| W1（全試験を前に置く収集） | od/collect | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/jso-update | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/jcg-senkaku | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/pla-tracker | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/proto | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/exercises | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/sat-ships | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/sat-confirm | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | od/translate | K6。unittest discover を収集の前に回す。門を絞る PR は別 | 2027-01-31 |
| W1（全試験を前に置く収集） | nc/collect | K5。npm test を収集の前に回す。PR の CI（nc/check、T3）を足した後に門を絞る | 2027-01-31 |
| W5（他のノードの出力を含む git add） | od/collect | K9。git add docs/data（ディレクトリ全体）。T7 で taiwan-mnd・jso に絞る | 2027-01-31 |
| W5（他のノードの出力を含む git add） | od/sat-ships | sat/publish.sh が git add -A -- docs/data/sat（sat-confirm の confirm/・ocean-monitor の chips/ocean/ を含む）。絞る PR は別 | 2027-01-31 |
| E4（bot の起動に頼る辺） | od/ew od/jso-update | K1。統幕の公開の後、警戒の指標が次の collect・pla・jcg・ew2 の後まで作り直されない。T7 で jso-update から ew を dispatch | 2027-01-31 |
| E4（bot の起動に頼る辺） | od/ew od/exercises | K1。site-clock が起こした exercises の後に ew が起きない。T7 で exercises から ew を dispatch | 2027-01-31 |
| E4（bot の起動に頼る辺） | od/health od/proto | K1・K4。bot が起こした proto の後に health が起きない（4 時間ごとの schedule で拾う） | 2027-01-31 |

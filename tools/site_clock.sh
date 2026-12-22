#!/usr/bin/env bash
# One long run of the site clock: steps the Observatory site's upkeep (UPKEEP_STEPS requests at most) every
# UPKEEP_EVERY seconds, translates headlines every TRANSLATE_EVERY seconds and starts the Joint Staff's
# intake (jso-update.yml) every JSO_DAY_EVERY / JSO_NIGHT_EVERY seconds, until RUN_SECONDS have passed. GitHub drops most short scheduled runs of this
# repository (11-17: upkeep ran 4 times instead of 72), so the work runs in one
# job that hands over to the next run when it ends (see site-clock.yml).
#
# The tokens are not in this script's environment (site-clock.yml): PUSH_TOKEN_FILE and
# UPKEEP_TOKEN_FILE name files (mode 600, in RUNNER_TEMP) that only tools/push_retry.sh,
# tools/site_upkeep.sh and the translation (UPKEEP_TOKEN_FILE, to hand translations to the site) read, when
# they need them; what this avoids is handing the tokens to every child process through the environment
# (the model server itself runs in a container that sees only the model, tools/llama_server.sh).
#
# Exit 1 (a red run, and site-clock.yml then does not hand over; the schedule restarts the chain) when
# - the site refused the upkeep token (401/403) even once (no more upkeep in this run then),
# - more than half of this run's upkeep rounds failed (about 30 rounds in a run, every 10 min),
# - the translation failed MAX_STREAK times in a row, or there were more than MAX_FAILS failures in all.
# The model server can stop in the middle of a run (2026-12-13 to 12-16: four runs, 40 min to 3 h 50 min in): before
# each translation the clock checks it and starts it again (tools/model_alive.sh, MODEL_RESTARTS times at most in a
# run). When it cannot be brought back, the rest of the run goes without the translation, as when the server did not
# start, and still hands over: the next run starts a new server.
# A failed publish never leaves a rebase half done or the commit behind (push_retry.sh --reset-on-fail):
# the next hour translates again from the newest main.
set -u
RUN_SECONDS=${RUN_SECONDS:-19800}          # 5 h 30 min (the job limit is 6 h)
# Upkeep every 10 minutes, 40 steps at most (a round ends when the site reports idle). Every 20 minutes
# exhausted D1's free daily row reads (5 million) by 12:00 JST on 2026-11-18 with the site's upkeep of then
# (an idle check read the whole news table); since observatory-watch's D1 row budget change (deciding what
# to do reads 2 rows) the site is stepped from here and visitors' reads start a step at most every 3 minutes.
# That site says so in /api/status ("upkeep": 2 or more). Before each round the clock reads it: without the
# mark (an older site, or the status could not be read) it falls back to the old pace, LEGACY_STEPS every
# LEGACY_EVERY, with a warning, so this change can never take the older site over the D1 quota.
UPKEEP_EVERY=${UPKEEP_EVERY:-600}          # 10 min (was 3 h)
UPKEEP_STEPS=${UPKEEP_STEPS:-40}
LEGACY_EVERY=${LEGACY_EVERY:-10800}        # 3 h, for a site without the mark
LEGACY_STEPS=${LEGACY_STEPS:-60}
SITE=${SITE:-https://observatory-watch.pages.dev}
export SITE
TRANSLATE_EVERY=${TRANSLATE_EVERY:-3600}   # 60 min
TRANSLATE_MINUTES=${TRANSLATE_MINUTES:-15}
TRANSLATE_MARGIN=${TRANSLATE_MARGIN:-120}   # seconds kept free after an hourly translation before the run ends
MAX_STREAK=${MAX_STREAK:-3}
MAX_FAILS=${MAX_FAILS:-10}
MODEL_RESTARTS=${MODEL_RESTARTS:-3}
here=$(cd "$(dirname "$0")" && pwd)
# site-clock.yml passes the outcome of its model server step: anything but success (the download failed or
# stalled) leaves this run without the translation, which is then neither tried nor counted as failing.
no_model=false
[ -n "${MODEL_SERVER:-}" ] && [ "$MODEL_SERVER" != success ] && {
  no_model=true
  echo "::warning title=site clock::モデルのサーバが起動していない（$MODEL_SERVER）: この回は翻訳せず、背景更新と起動だけを続ける"
  docker rm -f llama >/dev/null 2>&1 || true   # one left starting when the step timed out
}
start=${CLOCK_START:-$(date +%s)}   # site-clock.yml: the start of the job
next_upkeep=$start; next_translate=$start; next_jso=$start; jso_starts=0
next_nk=$start; nk_starts=0
upkeeps=0; translations=0; fails=0
upkeep_fails=0; upkeep_denied=false; last_legacy=""; translate_streak=0; worst_translate=0

upkeep() {
  STEPS=$1 bash "$here/site_upkeep.sh"
}

# Only where site-clock.yml started the server (MODEL_SERVER=success): true when it answers, after starting it
# again if it had stopped (MODEL_RESTARTS times at most in a run). When it cannot be brought back (a restart that does
# not answer, or the restarts used up), no_model is set for the rest of the run: the translation is then neither
# tried nor counted as failing, so three failures in a row cannot turn the run red and skip the hand-over.
model_restarts=0; model_lost=false
model_ok() {
  [ "${MODEL_SERVER:-}" = success ] || return 0
  local rc
  if [ "$model_restarts" -lt "$MODEL_RESTARTS" ]; then bash "$here/model_alive.sh" --restart; rc=$?
  else bash "$here/model_alive.sh"; rc=$?; fi
  case $rc in
    0) return 0 ;;
    2) model_restarts=$((model_restarts+1)); return 0 ;;
    3) model_restarts=$((model_restarts+1)) ;;
  esac
  no_model=true; model_lost=true
  echo "::warning title=site clock::モデルのサーバを取り戻せない（起こし直し $model_restarts 回）: この回の残りは翻訳せず、背景更新と起動と次の回への引き継ぎを続ける"
  return 1
}

# The site's upkeep version from /api/status ("upkeep"); 0 when it is missing or cannot be read.
site_upkeep_version() {
  local v
  v=$(curl -sS -m 20 -H 'Accept: application/json' "$SITE/api/status" 2>/dev/null \
      | python3 -c 'import json,sys; v=json.load(sys.stdin).get("upkeep"); print(v if isinstance(v,int) and not isinstance(v,bool) else 0)' 2>/dev/null)
  echo "${v:-0}"
}

translate() {
  mkdir -p docs/data/translations
  local push=--push
  [ "${quick_off:-false}" = true ] && push=   # the site does not hand out its headlines: read /api/feeds
  python -m translate.headlines --model "$MODEL" --minutes "$TRANSLATE_MINUTES" $push || return 1
  git add docs/data/translations
  git diff --cached --quiet && return 0
  git commit -q -m "データ更新: 見出しの翻訳 ($(date -u +%Y-%m-%dT%H:%MZ))"
  bash "$here/push_retry.sh" --tries 3 --reset-on-fail --title "site clock"
}

# Right after each upkeep round (which collects), the new headlines are translated and handed to the site
# (translate.headlines --push: GET and POST /api/maintenance/translations with the upkeep token), then a short
# upkeep round rebuilds the news feed, so a headline is shown in Japanese minutes after it was collected. The
# files are only written here; translate() commits them every hour (a push every 10 minutes would start a
# GitHub Pages build each time). A failed quick round is only counted (the hourly round and the site's
# 30-minute pull from Pages stay as before).
QUICK_MINUTES=${QUICK_MINUTES:-6}
QUICK_STEPS=${QUICK_STEPS:-6}
# Stopped for the rest of the run when the site refuses (exit 4: 401/403/404, no UPKEEP_TOKEN on the site or another
# value), with one warning. A passing failure (exit 3: network, 5xx) is only counted and the next round tries again.
quick_rounds=0; quick_fails=0; quick_off=false
translate_quick() {
  [ "$no_model" = false ] && [ "$quick_off" = false ] && [ -n "${UPKEEP_TOKEN_FILE:-}" ] && [ -s "$UPKEEP_TOKEN_FILE" ] || return 0
  model_ok || return 0
  mkdir -p docs/data/translations
  local out rc
  out=$(python -m translate.headlines --model "$MODEL" --minutes "$QUICK_MINUTES" --push --site-only 2>&1); rc=$?
  if [ $rc = 4 ]; then
    quick_off=true
    printf '%s\n' "$out" | grep '^::warning' || true
    echo "::warning title=site clock::サイトが未訳の見出しの受け渡しを断った（上の警告。401/403/404 なら UPKEEP_TOKEN が両側で揃っているか、宛先違いなら SITE）: 取得直後の翻訳を止め、1 時間ごとの翻訳だけにする"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^::notice title=translate::/quick translate: /'
  if [ $rc != 0 ]; then quick_fails=$((quick_fails+1)); return 0; fi
  quick_rounds=$((quick_rounds+1))
  case "$out" in *'saved by the site '[1-9]*) sleep 5; upkeep "$QUICK_STEPS" >/dev/null || true ;; esac
}

# Start a workflow of this repository on main (workflow_dispatch) with the push token: echo the HTTP code (204 = started).
dispatch() {
  local hfile code
  hfile=$(mktemp)
  { printf 'Authorization: Bearer '; cat -- "$PUSH_TOKEN_FILE"; printf '\n'; } > "$hfile"
  code=$(curl -sS -m 20 -o /dev/null -w '%{http_code}' -X POST -H "@$hfile" -H 'Accept: application/vnd.github+json' \
         "${GITHUB_API_URL:-https://api.github.com}/repos/$GITHUB_REPOSITORY/actions/workflows/$1/dispatches" \
         -d "$2") || code=000
  rm -f -- "$hfile"
  echo "${code:-000}"
}
can_dispatch() {
  [ -n "${PUSH_TOKEN_FILE:-}" ] && [ -s "$PUSH_TOKEN_FILE" ] && [ -n "${GITHUB_REPOSITORY:-}" ]
}

# Exercises (exercises.yml) are due every 3 hours, but GitHub drops most of its scheduled runs: start it
# (force: false, so it still checks that it is due) when the newest main's collection is 150 min old or more.
EXERCISES_DUE=${EXERCISES_DUE:-9000}
exercises_kick() {
  can_dispatch || return 0
  git fetch -q origin main 2>/dev/null || return 0
  local last age code
  last=$(git show origin/main:docs/data/exercises/status.json 2>/dev/null \
         | python3 -c 'import json,sys; print(int(json.load(sys.stdin).get("generatedAt", 0)) // 1000)' 2>/dev/null) || last=0
  age=$(( $(date +%s) - ${last:-0} ))
  [ "$age" -ge "$EXERCISES_DUE" ] || return 0
  code=$(dispatch exercises.yml '{"ref":"main","inputs":{"force":"false"}}')
  if [ "$code" = 204 ]; then echo "exercises: last collection $((age/60)) min ago, started exercises.yml"
  else echo "::warning title=site clock::exercises.yml を起動できなかった（HTTP $code）"; fi
}

# NOTAM military notices and launch zones (notam-military.yml) are due every 2 hours, but GitHub ran its schedule
# only 2 or 3 times a day (2026-11-29: 03:57, 22:14, 14:33 UTC; the 区域 screen was 9 hours old). Start it from here
# when the newest main's notices were read NOTAM_DUE seconds ago or more. Checked every NOTAM_CHECK seconds.
NOTAM_DUE=${NOTAM_DUE:-6300}       # 105 min
NOTAM_CHECK=${NOTAM_CHECK:-900}    # 15 min
notam_kick() {
  can_dispatch || return 0
  git fetch -q origin main 2>/dev/null || true   # unreadable: the notices count as overdue (one run reads them again)
  local last age code
  last=$(git show origin/main:docs/data/notam/meta.json 2>/dev/null \
         | python3 -c 'import json,sys,datetime; print(int(datetime.datetime.fromisoformat(json.load(sys.stdin)["retrieved_utc"].replace("Z","+00:00")).timestamp()))' 2>/dev/null) || last=0
  age=$(( $(date +%s) - ${last:-0} ))
  [ "$age" -ge "$NOTAM_DUE" ] || return 0
  code=$(dispatch notam-military.yml '{"ref":"main"}')
  if [ "$code" = 204 ]; then echo "notam: last read $((age/60)) min ago, started notam-military.yml"
  else echo "::warning title=site clock::notam-military.yml を起動できなかった（HTTP $code）"; fi
}

# The Joint Staff's releases (jso-update.yml) come out in the JST day, at any hour, and its schedule (twice a day)
# ran hours late (2026-11-24: the 12:17 JST run started at 22:48). Start it from here every JSO_DAY_EVERY seconds
# from 08:00 to 23:59 JST and every JSO_NIGHT_EVERY seconds at night. One run reads the list page once (and the PDF
# of a new release only); it keeps its own concurrency group with collect.yml, so a start while one is running waits.
# The schedule in jso-update.yml stays as the fallback when this chain is down.
JSO_DAY_EVERY=${JSO_DAY_EVERY:-1800}       # 30 min
JSO_NIGHT_EVERY=${JSO_NIGHT_EVERY:-7200}   # 2 h
# Seconds to the next start: JSO_DAY_EVERY from 08:00 JST; at night JSO_NIGHT_EVERY, but never past 08:00 JST.
jso_every() {
  local h m s left
  read -r h m s < <(TZ=Asia/Tokyo date '+%H %M %S')
  h=$((10#$h)); m=$((10#$m)); s=$((10#$s))
  if [ "$h" -ge 8 ]; then echo "$JSO_DAY_EVERY"; return; fi
  left=$(( (8 - h) * 3600 - m * 60 - s ))
  [ "$left" -lt 60 ] && left=60
  if [ "$left" -lt "$JSO_NIGHT_EVERY" ]; then echo "$left"; else echo "$JSO_NIGHT_EVERY"; fi
}
jso_kick() {
  can_dispatch || return 0
  local code
  code=$(dispatch jso-update.yml '{"ref":"main"}')
  if [ "$code" = 204 ]; then jso_starts=$((jso_starts+1))
  else echo "::warning title=site clock::jso-update.yml を起動できなかった（HTTP $code）"; fi
}

# The intake of the North Korean launch record (nk-update.yml) reads the Ministry of Defense's list once (and the
# pages of new releases only) and asks nk-missile-tests for its newest commit. It is started from here at the start of a
# run and then every NK_EVERY seconds; the schedule in nk-update.yml (three times a day) stays as the fallback when this
# chain is down. A start while one is running waits (its own concurrency group).
NK_EVERY=${NK_EVERY:-3600}                 # 60 min
nk_kick() {
  can_dispatch || return 0
  local code
  code=$(dispatch nk-update.yml '{"ref":"main"}')
  if [ "$code" = 204 ]; then nk_starts=$((nk_starts+1))
  else echo "::warning title=site clock::nk-update.yml を起動できなかった（HTTP $code）"; fi
}

while :; do
  now=$(date +%s)
  [ $((now - start)) -ge "$RUN_SECONDS" ] && break
  if [ "$now" -ge "$next_upkeep" ] && [ "$upkeep_denied" = false ]; then
    version=$(site_upkeep_version); steps=0
    if [ "$version" -ge 2 ]; then steps=$UPKEEP_STEPS
    elif [ -z "$last_legacy" ] || [ $((now - last_legacy)) -ge "$LEGACY_EVERY" ]; then
      echo "::warning title=site clock::/api/status に upkeep 2 以上の印がない（$version）: 旧来の $((LEGACY_EVERY/60)) 分ごと・$LEGACY_STEPS 手で進める"
      steps=$LEGACY_STEPS; last_legacy=$now
    fi
    if [ "$steps" -gt 0 ]; then
      upkeep "$steps"; rc=$?
      if [ $rc = 0 ]; then upkeeps=$((upkeeps+1)); [ "$version" -ge 2 ] && translate_quick
      else
        fails=$((fails+1)); upkeep_fails=$((upkeep_fails+1))
        [ $rc = 3 ] && upkeep_denied=true
      fi
    fi
    next_upkeep=$((now + UPKEEP_EVERY))
  fi
  now=$(date +%s)
  if [ "$now" -ge "$next_translate" ] && [ $((now - start + TRANSLATE_MINUTES*60 + TRANSLATE_MARGIN)) -lt "$RUN_SECONDS" ]; then
    if [ "$no_model" = true ] || ! model_ok; then :
    elif translate; then translations=$((translations+1)); translate_streak=0
    else
      fails=$((fails+1)); translate_streak=$((translate_streak+1))
      echo "::warning title=site clock::翻訳または公開に失敗（$translate_streak 回続けて）"
    fi
    [ $translate_streak -gt $worst_translate ] && worst_translate=$translate_streak
    exercises_kick
    next_translate=$((now + TRANSLATE_EVERY))
  fi
  now=$(date +%s)
  if [ "$now" -ge "${next_notam:-0}" ]; then
    notam_kick
    next_notam=$((now + NOTAM_CHECK))
  fi
  now=$(date +%s)
  if [ "$now" -ge "$next_jso" ]; then
    jso_kick
    next_jso=$((now + $(jso_every)))
  fi
  now=$(date +%s)
  if [ "$now" -ge "$next_nk" ]; then
    nk_kick
    next_nk=$((now + NK_EVERY))
  fi
  sleep "${TICK:-30}"
done
echo "::notice title=site clock::$([ "$model_lost" = true ] && echo "model server lost after $model_restarts restarts, " || { [ "$no_model" = true ] && echo "no model server, "; })upkeep $upkeeps ok / $upkeep_fails failed, translation $translations (right after collection: $quick_rounds, failed $quick_fails), jso-update started $jso_starts, nk-update started $nk_starts, failures $fails (longest run of translation failures: $worst_translate)$([ "$model_restarts" -gt 0 ] && [ "$model_lost" = false ] && echo ", model server restarted $model_restarts")"
ok=true
[ "$upkeep_denied" = true ] && { echo "::error title=site clock::/api/maintenance がトークンを拒否した（Secret UPKEEP_TOKEN をサイト側の値と合わせる）"; ok=false; }
[ $((upkeep_fails * 2)) -gt $((upkeeps + upkeep_fails)) ] && { echo "::error title=site clock::背景更新が $((upkeeps + upkeep_fails)) 回中 $upkeep_fails 回失敗"; ok=false; }
[ "$worst_translate" -ge "$MAX_STREAK" ] && { echo "::error title=site clock::翻訳が $worst_translate 回続けて失敗"; ok=false; }
[ "$fails" -gt "$MAX_FAILS" ] && { echo "::error title=site clock::失敗が $fails 回"; ok=false; }
[ "$ok" = true ]

#!/usr/bin/env bash
# Checks that the model server started by tools/llama_server.sh (the container "llama") answers, and with
# --restart starts it again when it does not. Called by tools/site_clock.sh before each translation.
#
#   bash tools/model_alive.sh [--restart] [--quiet]
#
# Exit 0: the server answers. 1: it does not (no restart asked). 2: it had stopped and answers again after
# `docker start`. 3: the restart was tried and the server still does not answer. --quiet: only the exit code
# (the clock uses it once its restarts in a run are used up, so a dead server does not fill the log every 10 min).
#
# The server stopped in the middle of the clock's run on 2026-12-14 and 2026-12-15 (2.5 to 3 hours after it
# started: a request cut off, then "Connection refused" until the run ended, and the run went red after three
# failed translations in a row). Nothing started it again, and the log kept nothing of why it stopped. So before
# the restart this prints, once per stop, the container's state (exit code, OOMKilled, the error) and the end of
# its output: the container is started again with `docker start` rather than a restart policy, which would start
# it before this could read how it ended.
#
# MODEL_URL (default http://127.0.0.1:8080), MODEL_WAIT (seconds to wait after the restart, default 180),
# DOCKER (the docker command, for the tests).
set -u
url=${MODEL_URL:-http://127.0.0.1:8080}
wait_s=${MODEL_WAIT:-180}
docker=${DOCKER:-docker}

restart=false; quiet=false
for a in "$@"; do
  case $a in --restart) restart=true ;; --quiet) quiet=true ;; *) echo "model_alive.sh: unknown argument $a" >&2; exit 64 ;; esac
done

up() { curl -sf -m 10 "$url/health" >/dev/null 2>&1; }

up && exit 0
[ "$quiet" = true ] && [ "$restart" = false ] && exit 1

state=$($docker inspect -f 'status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{.State.Error}} finished={{.State.FinishedAt}}' llama 2>/dev/null) \
  || state='no container'
echo "::warning title=llama::モデルのサーバが応答しない（$state）"
# The end of its output, where llama-server says why it stopped (a line at most 300 characters: the output can carry
# whole prompts).
$docker logs --tail 30 llama 2>&1 | cut -c1-300 | sed 's/^/llama: /'

[ "$restart" = true ] || exit 1
if ! $docker start llama >/dev/null 2>&1; then
  echo "::warning title=llama::docker start llama に失敗した"
  exit 3
fi
deadline=$(( $(date +%s) + wait_s ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  up && { echo "::notice title=llama::モデルのサーバを起こし直した（$state）"; exit 2; }
  sleep "${MODEL_POLL:-5}"
done
echo "::warning title=llama::起こし直したモデルのサーバが ${wait_s} 秒たっても応答しない"
$docker logs --tail 10 llama 2>&1 | cut -c1-300 | sed 's/^/llama: /'
exit 3

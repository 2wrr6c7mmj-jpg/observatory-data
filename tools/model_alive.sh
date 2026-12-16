#!/usr/bin/env bash
# Checks that the model server started by tools/llama_server.sh (the container "llama") answers, and with
# --restart brings it back when it does not. Called by tools/site_clock.sh before each translation.
#
#   bash tools/model_alive.sh [--restart]
#
# Exit 0: the server answers. 1: it does not (no restart asked). 2: it did not answer and answers again after the
# restart. 3: the restart was tried and the server still does not answer.
#
# The server stopped in the middle of the clock's run four times from 2026-12-13 to 12-16 (40 min to 3 h 50 min after
# it started, after 107 to 167 headlines: a request cut off, then "Connection refused" until the run ended). Nothing
# started it again, and the log kept nothing of why it stopped. So before the restart this prints the container's
# state (exit code, OOMKilled, the error) and the end of its output. A stopped container is started again with
# `docker start` rather than a restart policy, which would start it before this could read how it ended; one that
# still runs but does not answer (stuck: the server answers 10 to 15 s after it starts) gets `docker restart`.
#
# MODEL_URL (default http://127.0.0.1:8080), MODEL_WAIT (seconds to wait after the restart, default 180),
# MODEL_POLL (seconds between checks, default 5), DOCKER (the docker command, for the tests).
set -u
url=${MODEL_URL:-http://127.0.0.1:8080}
wait_s=${MODEL_WAIT:-180}
docker=${DOCKER:-docker}
restart=false
for a in "$@"; do
  case $a in --restart) restart=true ;; *) echo "model_alive.sh: unknown argument $a" >&2; exit 64 ;; esac
done

up() { curl -sf -m 10 "$url/health" >/dev/null 2>&1; }
# The end of the server's output, each line cut to 300 characters (not bytes: the headlines are Japanese, Chinese
# and Korean) and marked "llama: ", so nothing in it can be read as an Actions command (::...).
tail_log() {
  $docker logs --tail "$1" llama 2>&1 \
    | python3 -c 'import sys
for line in sys.stdin.buffer:
    print("llama: " + line.decode("utf-8", "replace").rstrip("\r\n")[:300])'
}

up && exit 0

state=$($docker inspect -f 'status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} error={{.State.Error}} finished={{.State.FinishedAt}}' llama 2>/dev/null) \
  || state='no container'
echo "::warning title=llama::モデルのサーバが応答しない（$state）"
tail_log 30

[ "$restart" = true ] || exit 1
case $state in
  status=running*) how=restart; $docker restart -t 10 llama >/dev/null 2>&1 ;;
  *) how=start; $docker start llama >/dev/null 2>&1 ;;
esac || { echo "::warning title=llama::docker $how llama に失敗した"; exit 3; }
deadline=$(( $(date +%s) + wait_s ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  up && { echo "::notice title=llama::モデルのサーバを起こし直した（docker $how。$state）"; exit 2; }
  sleep "${MODEL_POLL:-5}"
done
echo "::warning title=llama::起こし直したモデルのサーバが ${wait_s} 秒たっても応答しない"
tail_log 10
exit 3

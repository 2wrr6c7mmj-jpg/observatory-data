#!/usr/bin/env bash
# Starts the local model server for translate.yml, exercises.yml and site-clock.yml, from pinned and
# verified parts only, and waits until it answers on http://127.0.0.1:8080.
#
#   bash tools/llama_server.sh [extra llama-server arguments, e.g. -np 1]
#   LLAMA_MODEL=gemma3-12b bash tools/llama_server.sh   (the headline translation: site-clock.yml, translate.yml)
#
# - llama.cpp: the official CPU server image (ghcr.io/ggml-org/llama.cpp, tag server-b12464, built
#   2026-11-17 from commit d3c3e242c16b8cbf51400fad410cd69b22d64f35), pulled by its digest, so docker
#   checks every byte. It runs in a container that sees only the model directory (read-only): no
#   checkout, no .git/config, no token.
# - Model, chosen by LLAMA_MODEL, each at a fixed commit, the file checked against its SHA-256 (the LFS oid on
#   Hugging Face) after every download and every cache restore:
#     qwen3-8b (default)  unsloth/Qwen3-8B-GGUF (Apache-2.0): exercises, transits, briefing
#     gemma3-12b          unsloth/gemma-3-12b-it-GGUF (Gemma Terms of Use, accepted by the owner 2026-12-11): the
#                         headline translation. Chosen from 86 real headlines translated by five open models
#                         (2026-12-11): the most natural headline Japanese with the fewest wrong facts, about as fast
#                         as Qwen3-8B on the runner. Not kept in the Actions cache (7.3 GB beside Qwen3-8B's 5 GB would
#                         go past the repository's 10 GB and push the exercises model out every few hours): downloaded
#                         at the start of each run.
# To move to newer versions, change the values below in one commit (and, for qwen3-8b, the cache key in
# exercises.yml and briefing-probe.yml, which carries MODEL_REV; gemma3-12b is not cached).
#
# The download gives up instead of hanging: an attempt ends when it is slower than 1 MB/s for 2 minutes, a
# dropped or cut attempt is resumed from where it stopped (curl -C -, up to 5 attempts), and all of it stops
# after DOWNLOAD_SECONDS (gemma3-12b 15 min, it usually takes about 1; qwen3-8b 40 min). site-clock.yml goes on without the translation
# when this step fails.
#
# The server log goes to $RUNNER_TEMP/server.log (LLAMA_LOG), as before.
set -euo pipefail
IMAGE=ghcr.io/ggml-org/llama.cpp@sha256:5b43086e3ba7ea5794d72904654f6cd41224a9b1c6ac0398f4940ee380d30f23
case "${LLAMA_MODEL:-qwen3-8b}" in
  qwen3-8b)
    MODEL_REPO=unsloth/Qwen3-8B-GGUF
    MODEL_REV=a6adef130ffb23ddaf1a62fec9dced968c9bc482
    MODEL_FILE=Qwen3-8B-Q4_K_M.gguf
    MODEL_SHA256=120307ba529eb2439d6c430d94104dabd578497bc7bfe7e322b5d9933b449bd4
    DOWNLOAD_DEFAULT=2400 ;;   # cached: downloaded only after a cache miss
  gemma3-12b)
    MODEL_REPO=unsloth/gemma-3-12b-it-GGUF
    MODEL_REV=d15e4c7dc21dc55d56bf8549db57a71ad8a2a35d
    MODEL_FILE=gemma-3-12b-it-Q4_K_M.gguf
    MODEL_SHA256=15b8fd9d8672cd4240c178c217ca781409291f34e353d2e913b29c7602ceb3ff
    DOWNLOAD_DEFAULT=900 ;;
  *) echo "::error title=llama::unknown LLAMA_MODEL ${LLAMA_MODEL}"; exit 1 ;;
esac

cache=${LLAMA_CACHE:-$HOME/.cache/llama}
dir="$cache/$MODEL_REV"
path="$dir/$MODEL_FILE"
log=${LLAMA_LOG:-${RUNNER_TEMP:-/tmp}/server.log}
mkdir -p "$dir"

verified() { [ -f "$path" ] && echo "$MODEL_SHA256  $path" | sha256sum -c --status; }

if ! verified; then
  [ -f "$path" ] && echo "::warning title=llama::cached model does not match its SHA-256, downloading again"
  rm -f "$path" "$path.part"
  deadline=$(( $(date +%s) + ${DOWNLOAD_SECONDS:-$DOWNLOAD_DEFAULT} )); got=false
  for attempt in 1 2 3 4 5; do
    left=$(( deadline - $(date +%s) )); [ "$left" -gt 30 ] || break
    if curl -fsSL --connect-timeout 30 --speed-limit 1048576 --speed-time 120 --max-time "$left" -C - \
        -o "$path.part" "https://huggingface.co/$MODEL_REPO/resolve/$MODEL_REV/$MODEL_FILE"; then
      got=true; break
    fi
    echo "::warning title=llama::download attempt $attempt of $MODEL_FILE stopped, $(stat -c %s "$path.part" 2>/dev/null || echo 0) bytes so far"
    [ "$attempt" = 5 ] || sleep 15
  done
  [ "$got" = true ] || { rm -f "$path.part"; echo "::error title=llama::could not download $MODEL_FILE"; exit 1; }
  mv "$path.part" "$path"
  verified || { rm -f "$path"; echo "::error title=llama::$MODEL_FILE does not match the pinned SHA-256"; exit 1; }
fi
echo "model $MODEL_REPO@$MODEL_REV/$MODEL_FILE (sha256 verified)"

docker pull -q "$IMAGE"
docker rm -f llama >/dev/null 2>&1 || true
docker run -d --name llama --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8080:8080 -v "$dir:/models:ro" "$IMAGE" \
  -m "/models/$MODEL_FILE" --jinja -c 8192 -t "$(nproc)" --host 0.0.0.0 --port 8080 "$@" >/dev/null
nohup docker logs -f llama > "$log" 2>&1 &

for i in $(seq 1 120); do
  curl -sf http://127.0.0.1:8080/health >/dev/null && { echo "ready after $((i*5)) s"; exit 0; }
  docker ps -q --filter name=^llama$ --filter status=running | grep -q . || break
  sleep 5
done
tail -40 "$log"; echo "::error title=llama::model server did not start"; exit 1

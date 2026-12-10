#!/usr/bin/env bash
# Probe only: downloads one GGUF file from Hugging Face (resolved by translate/eval/pick.py) and starts the same
# pinned llama.cpp server image as tools/llama_server.sh. Prints the repo, revision, file and SHA-256 it used.
set -euo pipefail
IMAGE=ghcr.io/ggml-org/llama.cpp@sha256:5b43086e3ba7ea5794d72904654f6cd41224a9b1c6ac0398f4940ee380d30f23
read -r REPO REV FILE SHA SIZE < <(python3 -I translate/eval/pick.py "$@")
echo "::notice title=model::$REPO@$REV/$FILE ($SIZE bytes, sha256 $SHA)"
dir=/home/runner/models; mkdir -p "$dir"; df -h / | tail -1
curl -fsSL --retry 3 --retry-delay 10 -o "$dir/$FILE" "https://huggingface.co/$REPO/resolve/$REV/$FILE"
echo "$SHA  $dir/$FILE" | sha256sum -c --status || { echo "::error title=model::sha256 mismatch"; exit 1; }
free -g
docker pull -q "$IMAGE"
docker run -d --name llama --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8080:8080 -v "$dir:/models:ro" "$IMAGE" \
  -m "/models/$FILE" --jinja -c 8192 -t "$(nproc)" --host 0.0.0.0 --port 8080 >/dev/null
nohup docker logs -f llama > "$RUNNER_TEMP/server.log" 2>&1 &
for i in $(seq 1 240); do
  curl -sf http://127.0.0.1:8080/health >/dev/null && { echo "ready after $((i*5)) s"; exit 0; }
  docker ps -q --filter name=^llama$ --filter status=running | grep -q . || break
  sleep 5
done
tail -40 "$RUNNER_TEMP/server.log"; echo "::error title=llama::model server did not start"; exit 1

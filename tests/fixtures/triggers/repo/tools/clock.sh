#!/usr/bin/env bash
# 見本の時計：Up を dispatch する
SITE=${SITE:-https://observatory-watch.pages.dev}
dispatch() {
  curl -sS -X POST "https://api.github.com/repos/$GITHUB_REPOSITORY/actions/workflows/$1/dispatches" -d "$2"
}
curl -sS "$SITE/api/status"
dispatch up.yml '{"ref":"main"}'

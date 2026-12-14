#!/usr/bin/env bash
# Deploys a given image tag with Docker Compose and rolls back automatically if the
# new container does not become healthy. Runs on the home-lab self-hosted runner.
#
# Usage: DEPLOY_DIR=/opt/setups-bot deploy/deploy.sh <image-tag>
set -Eeuo pipefail

NEW_TAG="${1:?usage: deploy.sh <image-tag>}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/setups-bot}"
STATE_FILE=".deployed-tag"
WAIT_TIMEOUT="${WAIT_TIMEOUT:-120}"

cd "$DEPLOY_DIR"
[[ -f .env ]] || { echo "::error::.env is missing in $DEPLOY_DIR"; exit 1; }

PREV_TAG="$(cat "$STATE_FILE" 2>/dev/null || true)"

deploy() {
  local tag="$1"
  # Shell env beats .env, so TAG here overrides the value in .env.
  TAG="$tag" docker compose pull bot
  TAG="$tag" docker compose up -d --wait --wait-timeout "$WAIT_TIMEOUT" bot
}

echo "Deploying ${NEW_TAG} (previous: ${PREV_TAG:-none})"
if deploy "$NEW_TAG"; then
  echo "$NEW_TAG" > "$STATE_FILE"
  docker image prune -f --filter "label=org.opencontainers.image.title=valorant-setups-bot" >/dev/null
  echo "Deployed ${NEW_TAG}"
  exit 0
fi

echo "::error::${NEW_TAG} did not become healthy"
docker compose logs --tail=80 bot || true

if [[ -n "$PREV_TAG" && "$PREV_TAG" != "$NEW_TAG" ]]; then
  echo "Rolling back to ${PREV_TAG}"
  deploy "$PREV_TAG"
fi
exit 1

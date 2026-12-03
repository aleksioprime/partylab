#!/usr/bin/env bash
set -euo pipefail
: "${SERVER_HOST:?}" "${SERVER_USER:?}" "${SSH_KEY:?}" "${KNOWN_HOSTS:?}"
[[ ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ ]]
keys=$(mktemp -d)
trap 'rm -rf "$keys"' EXIT
umask 077
printf '%s\n' "$SSH_KEY" > "$keys/key"
printf '%s\n' "$KNOWN_HOSTS" > "$keys/known_hosts"
remote=(ssh -p "${SSH_PORT:-22}" -i "$keys/key" -o BatchMode=yes -o IdentitiesOnly=yes
    -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$keys/known_hosts"
    -o ConnectTimeout=15 -o ServerAliveInterval=30 "$SERVER_USER@$SERVER_HOST")
"${remote[@]}" 'mkdir -p ~/partylab'
tar -C infra/aledev -czf - compose.yaml partylab.nginx.conf configure-https.sh |
    "${remote[@]}" 'tar -C ~/partylab -xzf -'
"${remote[@]}" bash -s -- "$GITHUB_SHA" <<'REMOTE'
set -euo pipefail
cd ~/partylab
export IMAGE_TAG="$1"
docker compose pull web
docker compose up -d --wait --wait-timeout 120 web
curl --fail --silent --show-error http://127.0.0.1:8317/healthz
printf 'IMAGE_TAG=%s\n' "$IMAGE_TAG" > .env.new
mv .env.new .env
REMOTE
if [[ ${CONFIGURE_HTTPS:-false} == true ]]; then
    "${remote[@]}" 'cd ~/partylab && bash configure-https.sh'
fi

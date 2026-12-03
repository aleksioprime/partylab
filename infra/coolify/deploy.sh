#!/usr/bin/env bash
set -euo pipefail
: "${COOLIFY_API:?}" "${COOLIFY_APP:?}" "${COOLIFY_TOKEN:?}" "${GITHUB_SHA:?}"
api=${COOLIFY_API%/}
request=(curl --fail --silent --show-error --max-time 45 -H "Authorization: Bearer $COOLIFY_TOKEN")
payload=$(jq -nc --arg tag "$GITHUB_SHA" '{data:[{key:"IMAGE_TAG",value:$tag,is_preview:false,is_literal:true}]}')
"${request[@]}" -o /dev/null -X PATCH "$api/applications/$COOLIFY_APP/envs/bulk" \
    -H 'Content-Type: application/json' --data "$payload"
deployment=$("${request[@]}" -X POST "$api/deploy?uuid=$COOLIFY_APP&force=false" | jq -er '.deployments[0].deployment_uuid')
for ((i=0; i<90; i++)); do
    status=$("${request[@]}" --retry 2 "$api/deployments/$deployment" | jq -er '.status')
    case "$status" in
        finished) echo "Coolify завершил развёртывание $deployment"; exit 0 ;;
        queued|in_progress|pending) sleep 10 ;;
        *) echo "Coolify вернул статус $status ($deployment)" >&2; exit 1 ;;
    esac
done
echo "Coolify не завершил развёртывание $deployment за 15 минут" >&2
exit 1

# Deployment Guide

## 1) Staging deploy

Staging is configured in `wrangler.jsonc` as `env.staging` (`name: roundword-staging`).

```bash
npm run build
uv run pywrangler deploy --env staging
```

For validation only:

```bash
uv run pywrangler deploy --dry-run --env ""
uv run pywrangler deploy --dry-run --env staging
```

## 2) Staging smoke checks

After staging deploy succeeds, run these quick checks against the staging worker URL:

```bash
curl -i "https://<staging-worker-url>/"
payload='{ "name":"테스트", "language":"en", "playerLimit":4, "tokenLength":6 }'
response_file="$(mktemp)"
trap 'rm -f "$response_file"' EXIT

create_http=$(curl -sS \
  -o "$response_file" \
  -w "%{http_code}" \
  -H 'Content-Type: application/json' \
  -X POST "https://<staging-worker-url>/api/rooms" \
  -d "$payload")
if [ "$create_http" -ne 201 ]; then
  echo "Room create failed: HTTP $create_http"
  exit 1
fi

export ROOM_CODE=$(jq -r '.session.roomCode' < "$response_file")
export ROOM_TOKEN=$(jq -r '.session.token' < "$response_file")

printf 'Create status: %s\n' "$create_http"
printf 'Room code: %s\n' "$ROOM_CODE"

echo "Immediate check:"
curl -sS -w "\\nHTTP %{http_code}\\n" \
  -H "Authorization: Bearer $ROOM_TOKEN" \
  "https://<staging-worker-url>/api/rooms/$ROOM_CODE"

echo "Wait at least 65 seconds, then check expiry:"
sleep 65
curl -sS -w "\\nHTTP %{http_code}\\n" \
  -H "Authorization: Bearer $ROOM_TOKEN" \
  "https://<staging-worker-url>/api/rooms/$ROOM_CODE"
```

- Confirm the room create response is `201` and static asset fallback works from root.
- Confirm immediate `GET /api/rooms/{code}` returns `200`.
- Confirm room expiry flow (`ROOM_IDLE_TTL_MS=60000`, `ROOM_FINISHED_TTL_MS=60000`, `ROOM_HARD_LIFETIME_MS=300000`) causes `GET /api/rooms/{code}` to return `404 ROOM_NOT_FOUND` after at least 65 seconds.
- In staging, TTL is intentionally short:
  - `ROOM_IDLE_TTL_MS=60000`
  - `ROOM_FINISHED_TTL_MS=60000`
  - `ROOM_HARD_LIFETIME_MS=300000`

## 3) Production deploy

Production is served from `https://roundword.donghyunlee.me`, and the production
configuration binds this custom domain directly.

Deploy production with the default production environment:

```bash
npm run build
uv run pywrangler deploy --env ""
```

`production` keeps current defaults and does not use the staging TTL overrides.

Production Korean dictionary validation requires the official API key as an encrypted Worker secret:

```bash
uv run pywrangler secret put STDICT_API_KEY --env ""
```

Do not place the key in `wrangler.jsonc`, browser code, repository files, or logs.

## 4) Version inspection and rollback

Inspect worker versions before/after release:

```bash
uv run pywrangler deployments list --env ""
uv run pywrangler deployments list --env staging
```

Rollback if needed:

```bash
uv run pywrangler rollback --env staging <version-id>
# production rollback
uv run pywrangler rollback --env "" <version-id>
```

## 5) Teardown

To remove staging-only resources after validation:

```bash
uv run pywrangler delete roundword-staging --env staging
```

If CLI access is unavailable, use Cloudflare dashboard: delete **roundword-staging** service and confirm no staging Durable Object alarms remain.

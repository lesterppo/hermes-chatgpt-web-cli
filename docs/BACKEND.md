# ChatGPT backend map (2026-12-23)

Mapped the same way as grok-web-cli: JS bundle mining + live
unauthenticated boundary probes. No authenticated session was used.

## Transport

- Base `https://chatgpt.com`; API under `/backend-api/` (426 operations
  in `catalog.json`, extracted from the `Request.safeGet/safePost/...`
  client in 37 entry bundles, 21 MB — `tools/extract_catalog.py`).
  Methods: GET 198, POST 176, PATCH 26, DELETE 22, PUT 4.
- Auth: session cookies (`__Secure-next-auth.session-token`, possibly
  chunked `.0/.1`, plus `cf_clearance`) → `GET /api/auth/session`
  returns `{accessToken, user}` → `Authorization: Bearer <token>` on
  `/backend-api/*`, with `oai-device-id` (uuid) and `oai-language`
  headers.
- Chat: `POST /backend-api/conversation`, SSE `data:` events,
  `message.content.parts` cumulative text, `conversation_id` +
  assistant `message.id` for multi-turn (`parent_message_id`).
- Sentinel: chat requires a requirements token
  (`POST /backend-api/sentinel/chat-requirements/prepare` →
  `.../finalize`, header `openai-sentinel-chat-requirements-token`).
  The CLI fetches/passes the token when issued; a proof-of-work
  requirement is classified `sentinel-required`, not solved.

## Verified live (unauthenticated, 2026-12-23)

- `GET /` 200; `GET /api/auth/session` → `{}` (no session).
- `GET /backend-api/models` / `conversations` → 401
  `{"detail":"Unauthorized"}` via plain curl; through the CLI (session
  call first) models returns a 5-model guest list and conversations
  an empty page. `automations` → 401 classified `auth-expired`.
- No Cloudflare challenge on API paths from the test egress.

## CLI surface

`--http` chat, `--doctor`, `--models`, `--list`, `--import-cookies`,
`actions [--search/--method]`, `call PATH_FRAGMENT [--param/--query/
--body/--yes]`, `call-path METHOD PATH`, shortcuts
`whoami/me/automations/projects/models-list`. Destructive operations
require `--yes`. Browser (Playwright) mode remains available.

## Deep test (2026-12-23)

Mock-dispatch of all 426 catalog operations (method + substituted path
verified), suite 9/9, fresh-home smoke, live unauthenticated boundary
above. Authenticated test 2026-12-23 with the owner's phone-extracted jar
(WebAPI Chat v1.11, session-token chunks + __cf_bm + oai-did, no
cf_clearance in jar): /api/auth/session returned {}, /backend-api/me
returned the guest shape (empty email), models/conversations guest
answers, automations 401, chat 403 "Unusual activity has been
detected from your device" (classified `unusual-activity`). So the
phone jar does not drive the backend from another machine's egress
— same result as Gemini/Claude; Grok remains the exception. In-app
generation on the phone is the remaining verification leg. Jar and
isolated auth deleted after the test.

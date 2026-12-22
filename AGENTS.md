# AGENTS.md

ChatGPT web CLI. Two backends:
- Browser (default): Playwright DOM automation, `--login` first.
- HTTP (`--http`): direct `/backend-api/` client mapped from JS bundles
  (docs/BACKEND.md). Cookie auth via `--import-cookies` (jar the owner
  exported; stored mode-600 in `~/.chatgpt-cli/auth.json`, never print
  values). Access token from `/api/auth/session`, Bearer on API calls.
- Catalog dispatcher: `actions/call/call-path` over `catalog.json`
  (426 operations); destructive ops need `--yes`.
- Sentinel proof-of-work is classified (`sentinel-required`), not solved.
- Tests: `python3 -m unittest test_chatgpt_http` (mock-dispatches every
  catalog operation; no network).
- Commits: author `lesterppo <lesterppo@users.noreply.github.com>` only.

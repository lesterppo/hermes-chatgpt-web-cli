# Hermes ChatGPT Web CLI

CLI for ChatGPT (chatgpt.com) via Playwright + Chrome browser profile. Designed as a native tool for [Hermes Agent](https://github.com/NousResearch/hermes-agent).

⚠️ **Cloudflare limitation**: ChatGPT has the strictest anti-bot protection of all AI platforms. Headless mode requires a successful `--login` first (visible browser, Cloudflare Turnstile auto-resolves). Once logged in, `cf_clearance` is saved to persistent profile.

## Quick Start

```bash
# One-time: opens visible browser, log in, Cloudflare auto-resolves
python chatgpt.py --login

# Then use normally (headless)
python chatgpt.py "Hello, ChatGPT!"
```

## Why Cloudflare blocks ChatGPT

| Platform | Cloudflare Policy |
|----------|-------------------|
| Claude | Allows API with valid sessionKey cookie |
| Kimi | Allows Playwright with Chrome fingerprint |
| **ChatGPT** | **Blocks everything except real browser** |

OpenAI's policy prevents programmatic access to the free web version. The `--login` flow opens a real browser where Turnstile auto-resolves, saving the clearance to disk.

## HTTP backend (direct /backend-api/, mapped 2026-12-23)

```bash
python chatgpt.py --import-cookies jar.txt   # session cookies you exported
python chatgpt.py --doctor                   # session + models classification
python chatgpt.py --http "Hello"             # direct API chat (SSE)
python chatgpt.py --models / --list
python chatgpt.py actions --search conversation   # 426-operation catalog
python chatgpt.py call automations
python chatgpt.py whoami
```

See `docs/BACKEND.md` for the backend map and verification status.

## Features

- **Zero API cost** — uses your Chrome browser session
- **Token-efficient** — `{"f":"/tmp/out.md","s":N,"b":N}` (~45 chars)
- **Model switching** — `-m gpt-4o`, `-m o1`, `-m gpt-4o-mini`
- **Multi-turn** — `-c chat.json`
- **Account save** — `--save-all` stores Firefox session

## Architecture

```
--login → visible Chrome → Cloudflare Turnstile (auto-resolve)
                         → cf_clearance saved to profile
                         → Subsequent calls: headless Playwright
```

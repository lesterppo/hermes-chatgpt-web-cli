"""ChatGPT tool — access chatgpt.com via Playwright + Chrome profile.

Registers a ``chatgpt`` tool using Playwright with Chrome profile cookies
to interact with chatgpt.com. ChatGPT's Cloudflare Turnstile requires a 
real browser fingerprint — headless mode works only after an initial
visible-browser login (--login) that saves cf_clearance.

Token efficiency: returns a JSON pointer (~50 tokens). 

Requirements (auto-detected via check_fn):
  - Playwright + Chromium installed
  - Chrome profile with ChatGPT session (or run --login once)
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime, timezone

CHATGPT_SCRIPT = Path.home() / ".hermes" / "scripts" / "chatgpt" / "chatgpt.py"


def _find_python() -> str:
    venv_python = Path(__file__).resolve().parent.parent / ".venv" / "bin" / "python3"
    if venv_python.exists():
        return str(venv_python)
    return "python3"


CHATGPT_PY = _find_python()


def check_chatgpt_requirements() -> bool:
    if not CHATGPT_SCRIPT.exists():
        return False
    # Check if auth file or Chrome profile exists
    auth_file = Path.home() / ".chatgpt-cli" / "auth.json"
    profile_dir = Path.home() / ".chatgpt-cli" / "chrome-profile"
    if auth_file.exists() or profile_dir.exists():
        return True
    # Fallback: check Firefox for session token
    import sqlite3, shutil
    for ud in Path("/mnt/c/Users").iterdir():
        if not ud.is_dir(): continue
        fp = ud / "AppData/Roaming/Mozilla/Firefox/Profiles"
        if not fp.exists(): continue
        for p in fp.iterdir():
            if not (p / "cookies.sqlite").exists(): continue
            try:
                t = Path(f"/tmp/cgpt_chk_{os.getpid()}.sqlite")
                shutil.copy2(str(p / "cookies.sqlite"), str(t))
                c = sqlite3.connect(str(t)); cur = c.cursor()
                cur.execute("SELECT count(*) FROM moz_cookies WHERE host LIKE '%chatgpt%' AND name LIKE '%session-token%'")
                cnt = cur.fetchone()[0]
                c.close(); t.unlink(missing_ok=True)
                if cnt > 0: return True
            except: pass
    return False


def _chatgpt_tool(
    prompt: str,
    model: str = "gpt-4o",
    conversation: str = "",
    fresh: bool = False,
    task_id: str | None = None,
) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tmpdir = Path(tempfile.gettempdir())
    out_file = tmpdir / f"chatgpt_{ts}.md"

    cmd = [
        CHATGPT_PY, str(CHATGPT_SCRIPT),
        "-m", model,
        "-o", str(out_file),
    ]
    if conversation:
        cmd.extend(["-c", conversation])
        if fresh:
            cmd.append("--new")

    cmd.append(prompt)

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=300,
            env={**os.environ},
        )
        if result.returncode != 0:
            stderr = result.stderr.strip()
            stdout = result.stdout.strip()
            err_detail = stderr or stdout or f"exit code {result.returncode}"
            if "cloudflare" in (stdout + stderr).lower():
                return json.dumps({
                    "ok": False, "err": "cloudflare",
                    "msg": "ChatGPT Cloudflare blocks headless. Run: chatgpt.py --login",
                }, ensure_ascii=False)
            if "no-auth" in stdout or "no-input" in stdout:
                return json.dumps({
                    "ok": False, "err": "no-auth",
                    "msg": "ChatGPT session not found. Log into chatgpt.com in Chrome or run --login.",
                }, ensure_ascii=False)
            return json.dumps({
                "ok": False, "err": "error", "msg": err_detail[:500],
            }, ensure_ascii=False)

        try:
            result_data = json.loads(result.stdout.strip())
        except json.JSONDecodeError:
            out_file.write_text(result.stdout.strip(), encoding="utf-8")
            size = out_file.stat().st_size
            code_blocks = result.stdout.count("```")
            result_data = {
                "ok": True, "f": str(out_file), "s": size, "b": code_blocks // 2,
            }

        return json.dumps(result_data, ensure_ascii=False)

    except subprocess.TimeoutExpired:
        return json.dumps({
            "ok": False, "err": "timeout",
            "msg": "ChatGPT query timed out after 300 seconds.",
        }, ensure_ascii=False)
    except FileNotFoundError:
        return json.dumps({
            "ok": False, "err": "missing-python",
            "msg": f"Python not found at {CHATGPT_PY}. Is the venv intact?",
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({
            "ok": False, "err": "error", "msg": str(e)[:500],
        }, ensure_ascii=False)


CHATGPT_SCHEMA = {
    "name": "chatgpt",
    "description": (
        "Send a prompt to ChatGPT (chatgpt.com) via Playwright browser automation. "
        "No paid API key needed — uses Chrome profile cookies. "
        "~15-25s latency. Requires one-time --login for Cloudflare clearance. "
        "\n\n"
        "CAPABILITIES: "
        "Text prompts, multi-turn conversations (use 'conversation' param), "
        "model switching (gpt-4o, gpt-4, gpt-4o-mini, o1, o3-mini). "
        "\n\n"
        "Returns a tiny JSON pointer — use read_file on 'f' to read the "
        "full response."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": "The text prompt to send to ChatGPT.",
            },
            "model": {
                "type": "string",
                "description": (
                    "Model: gpt-4o (default, multimodal), gpt-4 (legacy), "
                    "gpt-4o-mini (fast/cheap), o1 (reasoning), o3-mini (fast reasoning)."
                ),
                "enum": ["gpt-4o", "gpt-4", "gpt-4o-mini", "o1", "o3-mini"],
                "default": "gpt-4o",
            },
            "conversation": {
                "type": "string",
                "description": (
                    "Path to conversation state file for multi-turn chats. "
                    "Example: '/tmp/chatgpt_chat.json'."
                ),
            },
            "fresh": {
                "type": "boolean",
                "description": "Start a brand-new conversation.",
                "default": False,
            },
        },
        "required": ["prompt"],
    },
}


from tools.registry import registry

registry.register(
    name="chatgpt",
    toolset="chatgpt",
    schema=CHATGPT_SCHEMA,
    handler=lambda args, **kw: _chatgpt_tool(
        prompt=args.get("prompt", ""),
        model=args.get("model", "gpt-4o"),
        conversation=args.get("conversation", ""),
        fresh=bool(args.get("fresh", False)),
        task_id=kw.get("task_id"),
    ),
    check_fn=check_chatgpt_requirements,
    emoji="🤖",
    max_result_size_chars=1000,
)

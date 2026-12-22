#!/usr/bin/env python3
"""
ChatGPT CLI — Playwright + Chrome profile (like Kimi).
⚠️ ChatGPT's Cloudflare Turnstile is the strictest of all AI platforms.
Headless mode works ONLY after a successful --login (visible browser).

Setup:
  python chatgpt.py --login    # One-time: opens chatgpt.com, log in, solve CAPTCHA
  python chatgpt.py "prompt"   # Then use normally

How it works:
  --login opens a visible browser (not headless). Cloudflare Turnstile 
  auto-resolves in a real browser. After login, cf_clearance is saved 
  to the persistent browser profile. Subsequent calls reuse it.
  
  If cf_clearance expires, re-run --login.

Note: This is the same architecture as Kimi CLI. ChatGPT's Cloudflare
is stricter, so the clearance expires faster.
"""

import os, sys, json, time, argparse, sqlite3, shutil
from pathlib import Path

HOME = Path.home()
DIR = HOME / ".chatgpt-cli"
ACCOUNTS_FILE = DIR / "accounts.json"
BASE = "https://chatgpt.com"
DEFAULT_MODEL = "gpt-4o"
_Q = False

def fail(c,r): print(json.dumps({"ok":False,"err":c,"msg":r},ensure_ascii=False)); sys.exit(1)
def log(m): print(m,file=sys.stderr,flush=True)
def info(m):
    if not _Q and sys.stderr.isatty(): print(f"[chatgpt] {m}",file=sys.stderr)

def load_accounts():
    if ACCOUNTS_FILE.exists():
        try: return json.loads(ACCOUNTS_FILE.read_text())
        except: pass
    return {}
def save_accounts(a):
    DIR.mkdir(parents=True,exist_ok=True)
    ACCOUNTS_FILE.write_text(json.dumps(a,indent=2))
    try: ACCOUNTS_FILE.chmod(0o600)
    except Exception: pass

def save_all_accounts():
    """Extract session info from Firefox."""
    for ud in Path("/mnt/c/Users").iterdir():
        if not ud.is_dir(): continue
        fp = ud / "AppData/Roaming/Mozilla/Firefox/Profiles"
        if not fp.exists(): continue
        for p in fp.iterdir():
            if not (p/"cookies.sqlite").exists(): continue
            try:
                t = Path(f"/tmp/cgs_{os.getpid()}.sqlite")
                shutil.copy2(str(p/"cookies.sqlite"),str(t))
                c = sqlite3.connect(str(t)); cur = c.cursor()
                cur.execute("SELECT name,value FROM moz_cookies WHERE host LIKE '%chatgpt%' OR host LIKE '%openai%'")
                ck = {n:v.strip('"') for n,v in cur.fetchall()}
                c.close(); t.unlink(missing_ok=True)
                for n,v in ck.items():
                    if n.startswith('__Secure-next-auth.session-token'):
                        label = p.name.replace(".default-release","").replace(".default","")[:15]
                        save_accounts({label: {"cookies": ck, "added": time.time()}})
                        print(f"✓ Saved: {label}")
                        return
            except: pass
    fail("no-auth","No ChatGPT session in Firefox. Log into chatgpt.com first.")

def list_accounts():
    a = load_accounts()
    if not a: print("No accounts. Run: --save-all"); return []
    for l, d in a.items():
        print(f"  {l}: {len(d.get('cookies',{}))} cookies")
    return list(a.keys())

def sync_chrome_profile():
    """Copy Chrome cookies for Playwright use."""
    chrome = None
    env = os.environ.get("CHATGPT_CHROME_PROFILE","")
    if env: chrome = Path(env)
    else:
        for ud in Path("/mnt/c/Users").iterdir():
            if not ud.is_dir(): continue
            c = ud / "AppData/Local/Google/Chrome/User Data"
            if c.exists(): chrome = c; break
    if not chrome: return None
    
    profile = DIR / "chrome-profile"
    profile.mkdir(parents=True,exist_ok=True)
    src = chrome / "Default" / "Cookies"
    mark = profile / ".synced"
    if mark.exists() and src.exists():
        try:
            if src.stat().st_mtime <= mark.stat().st_mtime: return str(profile)
        except: pass
    info("Syncing Chrome profile...")
    for item in ["Default/Cookies","Default/Cookies-journal","Local State"]:
        sp = chrome/item; dp = profile/item
        if sp.exists():
            dp.parent.mkdir(parents=True,exist_ok=True)
            try: shutil.copy2(str(sp),str(dp))
            except: pass
    mark.touch()
    return str(profile)

def browser_login():
    """Open visible browser for ChatGPT login + Cloudflare Turnstile."""
    from playwright.sync_api import sync_playwright
    profile = str(DIR / "browser-profile")
    Path(profile).mkdir(parents=True,exist_ok=True)
    
    info("Opening browser... Log into ChatGPT and solve any Cloudflare challenge.")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            profile, headless=False,
            viewport={'width':1280,'height':800},
            args=['--no-sandbox','--disable-gpu','--disable-blink-features=AutomationControlled'])
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto(BASE, wait_until='domcontentloaded')
        
        for i in range(600):
            try:
                body = pg.locator('body').inner_text()[:500]
                if 'ChatGPT' in body and 'Log in' not in body[:300]:
                    DIR.mkdir(parents=True,exist_ok=True)
                    (DIR/"auth.json").write_text(json.dumps({"logged_in":True,"saved_at":time.time()},indent=2))
                    info("Login successful! You can close the browser.")
                    ctx.close()
                    print(json.dumps({"ok":True,"msg":"Login complete"},ensure_ascii=False))
                    return
            except: pass
            if i%60==0 and i>0: info(f"Waiting... ({i}s)")
            time.sleep(1)
        ctx.close()
        fail("login-timeout","Login not detected within 10 minutes.")

def extract_response(body, prompt):
    """Extract ChatGPT response after the prompt in page body."""
    idx = body.find(prompt[:30])
    if idx < 0: return ''
    after = body[idx + min(len(prompt), 30):]
    lines = []; skip = True
    for line in after.split('\n'):
        line = line.strip()
        if not line: continue
        if skip and len(line) > 3: skip = False
        if not skip:
            if line in ('Regenerate','Copy','Read aloud','4o','o1','o3','o4-mini'): break
            if line == 'ChatGPT' and len(lines) > 0: continue
            lines.append(line)
    return '\n'.join(lines)

def chatgpt_chat(prompt, model=DEFAULT_MODEL, conv_url=None, profile_path=None):
    from playwright.sync_api import sync_playwright
    
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            profile_path, headless=True,
            viewport={'width':1280,'height':800},
            args=['--no-sandbox','--disable-gpu'])
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        
        url = conv_url or BASE
        pg.goto(url, wait_until='domcontentloaded', timeout=20000)
        time.sleep(6)
        
        title = pg.title()
        if 'Just a moment' in title:
            ctx.close()
            fail("cloudflare","ChatGPT Cloudflare blocks headless. Run: chatgpt.py --login")
        
        # Find or focus the input
        prompt_box = pg.locator('#prompt-textarea, textarea, div[role="textbox"], [contenteditable="true"]').first
        if prompt_box.count() == 0:
            # Try clicking in the input area
            pg.mouse.click(640, 600); time.sleep(1)
            prompt_box = pg.locator('#prompt-textarea, textarea, div[role="textbox"], [contenteditable="true"]').first
        
        if prompt_box.count() == 0:
            ctx.close()
            fail("no-input","Chat input not found. Session may have expired. Run --login.")
        
        prompt_box.click(force=True); time.sleep(0.5)
        prompt_box.fill(prompt); time.sleep(0.5)
        pg.keyboard.press('Enter'); time.sleep(2)
        
        text = ""; deadline = time.time() + 180
        pre = len(pg.locator('body').inner_text())
        last = pre; stable = 0
        
        while time.time() < deadline:
            body = pg.locator('body').inner_text()
            cur = len(body)
            if cur > last: last = cur; stable = 0
            else: stable += 1
            if cur > pre + 100 and stable >= 5:
                text = extract_response(body, prompt)
                if text: break
            time.sleep(0.5)
        
        url = pg.url
        ctx.close()
        
        if not text: raise Exception("empty-response")
        return text, url

def load_conv(p):
    try: return json.loads(Path(p).read_text()) if Path(p).exists() else {}
    except: return {}
def save_conv(p,s):
    Path(p).parent.mkdir(parents=True,exist_ok=True)
    Path(p).write_text(json.dumps(s,indent=2,ensure_ascii=False))

# ---------------------------------------------------------------------------
# Direct HTTP backend (mapped 2026-12-23 from chatgpt.com JS bundles;
# see docs/BACKEND.md). Auth: session cookies you export yourself
# (--import-cookies) -> access token via GET /api/auth/session -> Bearer
# on /backend-api/*. Catalog dispatcher over catalog.json (426 operations).
# ---------------------------------------------------------------------------
import re, uuid, urllib.request, urllib.error, http.client

AUTH_FILE = DIR / "auth.json"
CATALOG_FILE = Path(__file__).resolve().parent / "catalog.json"
DESTRUCTIVE_RE = re.compile(
    r"(delete|remove|revoke|archive|clear|purge|uninstall|disconnect)",
    re.IGNORECASE)

class ChatGPTHTTPError(Exception):
    def __init__(self, code, msg, status=None):
        super().__init__(msg)
        self.code, self.msg, self.status = code, msg, status

def classify_http_error(status, text=""):
    low = (text or "").lower()
    if status == 401:
        return "auth-expired"
    if status == 403 and ("cloudflare" in low or "challenge" in low
                          or "just a moment" in low):
        return "bot-blocked"
    if "unusual activity" in low:
        return "unusual-activity"
    if status == 403:
        return "forbidden"
    if status == 404:
        return "not-found"
    if status == 429:
        return "rate-limited"
    if "sentinel" in low or "proof" in low:
        return "sentinel-required"
    return f"http-{status}"

def parse_cookie_jar(text):
    """Parse Netscape cookies.txt, JSON, or a Cookie header string.
    Keeps chatgpt.com / openai.com cookies when a domain is present."""
    cookies = {}
    text = text.strip()
    if not text:
        return cookies
    if text.startswith("{") or text.startswith("["):
        try:
            data = json.loads(text)
            items = data.items() if isinstance(data, dict) else (
                (c.get("name"), c.get("value")) for c in data
                if isinstance(c, dict))
            for k, v in items:
                if k and v is not None:
                    cookies[str(k)] = str(v)
            return cookies
        except Exception:
            pass
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:  # Netscape format
            domain, name, value = parts[0], parts[5], parts[6]
            if "chatgpt" in domain or "openai" in domain:
                cookies[name] = value
            continue
        for pair in line.split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                k = k.strip()
                # Repair export-mangled names (leading __ dropped by
                # notes/clipboard round-trips, seen live 2026-12-23).
                if k.startswith("Secure-next-auth."):
                    k = "__" + k
                cookies[k] = v.strip()
    return cookies

def save_auth_cookies(cookies):
    DIR.mkdir(parents=True, exist_ok=True)
    AUTH_FILE.write_text(json.dumps({"cookies": cookies}))
    try:
        AUTH_FILE.chmod(0o600)
    except Exception:
        pass

def load_auth():
    if AUTH_FILE.exists():
        try:
            return json.loads(AUTH_FILE.read_text())
        except Exception:
            pass
    return {}

class ChatGPTHTTP:
    def __init__(self, auth=None, opener=None):
        self.auth = auth if auth is not None else load_auth()
        self.cookies = self.auth.get("cookies", {})
        self._opener = opener or urllib.request.urlopen
        self._access_token = self.auth.get("access_token")
        self.device_id = str(uuid.uuid4())

    def _headers(self, extra=None):
        h = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/131.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": BASE, "Referer": BASE + "/",
            "oai-device-id": self.device_id,
            "oai-language": "en-US",
        }
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in
                                    self.cookies.items())
        if self._access_token:
            h["Authorization"] = f"Bearer {self._access_token}"
        if extra:
            h.update(extra)
        return h

    def _request(self, method, path, body=None, extra_headers=None):
        last = None
        for attempt in range(4):
            if attempt:
                time.sleep(0.4 * attempt)
            data = json.dumps(body).encode() if body is not None else None
            req = urllib.request.Request(BASE + path, data=data,
                                         headers=self._headers(extra_headers),
                                         method=method)
            try:
                with self._opener(req, timeout=120) as r:
                    return r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "replace")
                raise ChatGPTHTTPError(classify_http_error(e.code, text),
                                       text[:300], e.code)
            except (urllib.error.URLError, http.client.HTTPException,
                    ConnectionError, TimeoutError) as e:
                last = e
        raise ChatGPTHTTPError("network", str(last)[:300])

    def session(self):
        text = self._request("GET", "/api/auth/session")
        data = json.loads(text) if text.strip() else {}
        if data.get("accessToken"):
            self._access_token = data["accessToken"]
        return data

    def ensure_token(self):
        if not self._access_token:
            self.session()
        return self._access_token

    def request_json(self, method, path, body=None, query=None):
        self.ensure_token()
        if query:
            qs = "&".join(f"{urllib.request.quote(str(k))}="
                          f"{urllib.request.quote(str(v))}"
                          for k, v in query.items())
            path = path + ("&" if "?" in path else "?") + qs
        text = self._request(method, path, body=body)
        if not text.strip():
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            lines = [l for l in text.splitlines() if l.strip()]
            parsed = []
            for line in lines:
                if line.startswith("data:"):
                    line = line[5:].strip()
                if line in ("", "[DONE]"):
                    continue
                try:
                    parsed.append(json.loads(line))
                except json.JSONDecodeError:
                    return {"text": text[:4000]}
            return {"stream_events": parsed}

    def models(self):
        return self.request_json("GET", "/backend-api/models")

    def list_conversations(self, limit=20, offset=0):
        return self.request_json(
            "GET", "/backend-api/conversations",
            query={"offset": offset, "limit": limit, "order": "updated"})

    def chat(self, prompt, model=DEFAULT_MODEL, conversation_id=None,
             parent_message_id=None):
        """POST /backend-api/conversation (SSE). Sentinel requirements
        token is fetched first when the backend issues one; a proof-of-
        work requirement is classified, not solved."""
        self.ensure_token()
        extra = {}
        try:
            reqs = self.request_json(
                "POST", "/backend-api/sentinel/chat-requirements/prepare",
                body={"p": ""})
            token = reqs.get("prepare_token") or reqs.get("token")
            if token:
                fin = self.request_json(
                    "POST", "/backend-api/sentinel/chat-requirements/finalize",
                    body={"prepare_token": token})
                final = fin.get("token") or fin.get("chat_requirements_token")
                if final:
                    extra["openai-sentinel-chat-requirements-token"] = final
        except ChatGPTHTTPError:
            pass  # conversation call will classify the real error
        body = {
            "action": "next",
            "messages": [{
                "id": str(uuid.uuid4()), "author": {"role": "user"},
                "content": {"content_type": "text", "parts": [prompt]},
            }],
            "model": model,
            "parent_message_id": parent_message_id or str(uuid.uuid4()),
            "conversation_id": conversation_id,
            "history_and_training_disabled": False,
        }
        body = {k: v for k, v in body.items() if v is not None}
        text = self._request("POST", "/backend-api/conversation",
                             body=body, extra_headers=extra)
        return parse_conversation_sse(text)

def parse_conversation_sse(text):
    """Fold /backend-api/conversation SSE into (text, conversation_id,
    message_id). Events: data: {message:{id,author,content:{parts}},
    conversation_id} ... data: [DONE]"""
    final_text, conv_id, msg_id = "", None, None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload in ("", "[DONE]"):
            continue
        try:
            ev = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if ev.get("conversation_id"):
            conv_id = ev["conversation_id"]
        msg = ev.get("message") or {}
        if (msg.get("author") or {}).get("role") == "assistant":
            parts = (msg.get("content") or {}).get("parts") or []
            joined = "".join(p for p in parts if isinstance(p, str))
            if joined:
                final_text = joined
                msg_id = msg.get("id")
    return final_text.strip(), conv_id, msg_id

def chatgpt_chat_http(prompt, model=DEFAULT_MODEL, conv_file=None,
                      fresh=False):
    auth = load_auth()
    if not auth.get("cookies"):
        fail("no-auth", "Not logged in. Run: python chatgpt.py "
                        "--import-cookies FILE (or --login for browser mode)")
    conv = {} if fresh or not conv_file else load_conv(conv_file)
    client = ChatGPTHTTP(auth)
    started = time.time()
    try:
        text, conv_id, msg_id = client.chat(
            prompt, model=model,
            conversation_id=conv.get("conversationId"),
            parent_message_id=conv.get("parentMessageId"))
    except ChatGPTHTTPError as e:
        fail(e.code, e.msg)
    if conv_id:
        conv["conversationId"] = conv_id
        conv["url"] = f"{BASE}/c/{conv_id}"
    if msg_id:
        conv["parentMessageId"] = msg_id
    if conv_file:
        save_conv(conv_file, conv)
    return text, time.time() - started

# --- catalog dispatcher -----------------------------------------------------
def load_catalog():
    if not CATALOG_FILE.exists():
        fail("no-catalog", f"catalog.json not found beside chatgpt.py "
                           f"({CATALOG_FILE})")
    return json.loads(CATALOG_FILE.read_text())

def find_operation(catalog, name):
    ops = catalog["operations"]
    exact = [o for o in ops if o["path"] == name
             or o["path"].removeprefix("/backend-api/") == name]
    if len(exact) == 1:
        return exact[0]
    low = name.lower()
    hits = [o for o in ops if low in o["path"].lower()]
    if len(hits) == 1:
        return hits[0]
    if hits:
        fail("ambiguous", "Multiple matches: " + ", ".join(
            f"{h['method']} {h['path']}" for h in hits[:12]))
    fail("unknown-action", f"No operation matching {name!r}. "
                           "Run: python chatgpt.py actions --search <text>")

def build_path(template, params):
    path = template
    for key in re.findall(r"\{([A-Za-z0-9_]+)\}", template):
        if key not in params:
            fail("missing-param", f"Path {template} needs --param {key}=...")
        path = path.replace("{" + key + "}",
                            urllib.request.quote(str(params[key]), safe=""))
    return path

def is_destructive(entry):
    return entry["method"] == "DELETE" or bool(
        DESTRUCTIVE_RE.search(entry["path"]))

def parse_kv(items):
    out = {}
    for item in items or []:
        if "=" not in item:
            fail("bad-arg", f"Expected key=value, got {item!r}")
        k, v = item.split("=", 1)
        try:
            out[k] = json.loads(v)
        except Exception:
            out[k] = v
    return out

def parse_body_arg(value):
    if value is None:
        return None
    if value.startswith("@"):
        return json.loads(Path(value[1:]).read_text())
    return json.loads(value)

def call_entry(client, entry, params=None, query=None, body=None, yes=False):
    if is_destructive(entry) and not yes:
        fail("needs-yes", f"{entry['method']} {entry['path']} is destructive; "
                          "re-run with --yes to confirm")
    path = build_path(entry["path"], params or {})
    return client.request_json(entry["method"], path, body=body, query=query)

SHORTCUTS = {
    "whoami": None,
    "models-list": "/backend-api/models",
    "me": "/backend-api/me",
    "automations": "/backend-api/automations",
    "projects": "/backend-api/gizmos/bootstrap",
}

def run_catalog_command(argv):
    cmd, rest = argv[0], argv[1:]
    catalog = load_catalog()
    if cmd == "actions":
        search, method = None, None
        for i, a in enumerate(rest):
            if a == "--search" and i + 1 < len(rest):
                search = rest[i + 1].lower()
            elif a == "--method" and i + 1 < len(rest):
                method = rest[i + 1].upper()
        rows = [o for o in catalog["operations"]
                if (not method or o["method"] == method)
                and (not search or search in o["path"].lower())]
        for o in rows:
            print(f"{o['method']:6} {o['path']}")
        print(json.dumps({"ok": True, "shown": len(rows),
                          "total_operations": len(catalog["operations"])}))
        return
    params, query, body, yes, positional = {}, {}, None, False, []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--param":
            params.update(parse_kv([rest[i + 1]])); i += 2
        elif a == "--query":
            query.update(parse_kv([rest[i + 1]])); i += 2
        elif a == "--body":
            body = parse_body_arg(rest[i + 1]); i += 2
        elif a == "--yes":
            yes = True; i += 1
        else:
            positional.append(a); i += 1
    client = ChatGPTHTTP()
    try:
        if cmd == "call":
            if not positional:
                fail("bad-arg", "Usage: chatgpt.py call PATH_FRAGMENT "
                                "[--param k=v] [--query k=v] "
                                "[--body JSON|@file] [--yes]")
            entry = find_operation(catalog, positional[0])
            result = call_entry(client, entry, params, query, body, yes)
        elif cmd == "call-path":
            if len(positional) < 2:
                fail("bad-arg", "Usage: chatgpt.py call-path METHOD PATH [...]")
            entry = {"method": positional[0].upper(), "path": positional[1]}
            result = call_entry(client, entry, params, query, body, yes)
        elif cmd in SHORTCUTS:
            if SHORTCUTS[cmd] is None:
                sess = client.session()
                user = sess.get("user") or {}
                result = {"authenticated": bool(sess.get("accessToken")),
                          "email": user.get("email"),
                          "name": user.get("name")}
                if not result["authenticated"]:
                    # Cookie auth can work on /backend-api/* even when
                    # /api/auth/session returns {} (seen live 2026-12-23).
                    try:
                        me = client.request_json("GET", "/backend-api/me")
                        if me.get("email"):
                            result = {"authenticated": True,
                                      "email": me.get("email"),
                                      "name": me.get("name"),
                                      "via": "/backend-api/me"}
                    except ChatGPTHTTPError:
                        pass
            else:
                entry = find_operation(catalog, SHORTCUTS[cmd])
                result = call_entry(client, entry, params, query, body, yes)
        else:
            fail("bad-arg", f"Unknown command {cmd!r}")
    except ChatGPTHTTPError as e:
        fail(e.code, e.msg)
    print(json.dumps(result, ensure_ascii=False)[:20000])

CATALOG_COMMANDS = {"actions", "call", "call-path"} | set(SHORTCUTS)

def main():
    global _Q
    p = argparse.ArgumentParser()
    p.add_argument("prompt",nargs="*"); p.add_argument("-p","--prompt-flag")
    p.add_argument("-m","--model",default=DEFAULT_MODEL)
    p.add_argument("-c","--conversation"); p.add_argument("--new",action="store_true")
    p.add_argument("-o","--output"); p.add_argument("--json",action="store_true")
    p.add_argument("-q","--quiet",action="store_true")
    p.add_argument("-l","--login",action="store_true")
    p.add_argument("--accounts",action="store_true")
    p.add_argument("--save-all",action="store_true")
    p.add_argument("--backend",choices=["browser","http"],default="browser")
    p.add_argument("--http",action="store_true",help="Direct /backend-api/ HTTP backend")
    p.add_argument("--models",action="store_true")
    p.add_argument("--list",action="store_true",dest="list_convs")
    p.add_argument("--doctor",action="store_true")
    p.add_argument("--import-cookies",metavar="FILE")
    if len(sys.argv) > 1 and sys.argv[1] in CATALOG_COMMANDS:
        run_catalog_command(sys.argv[1:])
        return
    args = p.parse_args()
    if args.quiet: _Q = True
    
    if args.import_cookies:
        cookies = parse_cookie_jar(Path(args.import_cookies).read_text())
        if not any(k.startswith("__Secure-next-auth.session-token")
                   for k in cookies):
            fail("no-auth","No chatgpt.com session-token cookie in that jar.")
        save_auth_cookies(cookies)
        print(json.dumps({"ok":True,"msg":f"Imported {len(cookies)} cookies (names only): "
                          + ",".join(sorted(cookies))}))
        return
    if args.doctor or args.models or args.list_convs:
        client = ChatGPTHTTP()
        try:
            if args.doctor:
                sess = client.session()
                out = {"ok":True,
                       "has_session_cookie": any(
                           k.startswith("__Secure-next-auth.session-token")
                           for k in client.cookies),
                       "authenticated": bool(sess.get("accessToken"))}
                if not out["authenticated"]:
                    try:
                        me = client.request_json("GET", "/backend-api/me")
                        out["authenticated"] = bool(me.get("email"))
                        out["auth_via"] = "/backend-api/me"
                    except ChatGPTHTTPError as e:
                        out["auth_err"] = e.code
                try:
                    m = client.models()
                    out["models_ok"] = True
                    out["model_count"] = len(m.get("models",[]))
                except ChatGPTHTTPError as e:
                    out["models_ok"] = False; out["models_err"] = e.code
                print(json.dumps(out,ensure_ascii=False))
            elif args.models:
                print(json.dumps(client.models(),ensure_ascii=False))
            else:
                print(json.dumps(client.list_conversations(),ensure_ascii=False))
        except ChatGPTHTTPError as e:
            fail(e.code,e.msg)
        return
    if args.login: browser_login(); return
    if args.save_all: save_all_accounts(); return
    if args.accounts: list_accounts(); return
    
    prompt = args.prompt_flag or (" ".join(args.prompt) if args.prompt else None)
    if not prompt and not sys.stdin.isatty(): prompt = sys.stdin.read().strip()
    if not prompt: p.print_help(); sys.exit(1)
    
    conv = load_conv(args.conversation) if args.conversation else {}
    if args.new: conv = {}
    conv_url = conv.get("url") if not args.new else None
    
    # Try Chrome profile first, fall back to browser profile
    profile = sync_chrome_profile()
    if not profile:
        profile = str(DIR / "browser-profile")
        if not Path(profile).exists():
            fail("no-auth","No profile. Run: chatgpt.py --login")
    
    if args.http or args.backend == "http":
        text, elapsed = chatgpt_chat_http(prompt, model=args.model,
                                          conv_file=args.conversation,
                                          fresh=args.new)
        log("[CHATGPT:DONE]")
        if args.output:
            op = Path(args.output); op.write_text(text,encoding="utf-8")
            print(json.dumps({"f":str(op),"s":op.stat().st_size,"b":text.count("```")//2},ensure_ascii=False))
        elif args.json:
            print(json.dumps({"ok":True,"text":text,"model":args.model,"t":round(elapsed,1)},ensure_ascii=False))
        else:
            print(text)
        return
    try:
        text, url = chatgpt_chat(prompt, model=args.model, conv_url=conv_url, profile_path=profile)
        log("[CHATGPT:DONE]")
        if args.conversation: conv["url"] = url; save_conv(args.conversation,conv)
        if args.output:
            op = Path(args.output); op.write_text(text,encoding="utf-8")
            print(json.dumps({"f":str(op),"s":op.stat().st_size,"b":text.count("```")//2},ensure_ascii=False))
        elif args.json:
            print(json.dumps({"ok":True,"text":text,"model":args.model},ensure_ascii=False))
        else:
            print(text)
    except SystemExit: raise
    except Exception as e: fail("error",str(e))

if __name__=="__main__":
    try: main()
    except SystemExit: raise
    except Exception as e: fail("error",str(e))

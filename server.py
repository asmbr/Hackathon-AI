"""Gaivota Order Desk: web server. Python 3.9+, standard library only.

Run:
  export AI_NIGHT_BASE_URL=...  AI_NIGHT_KEY=...          (model gateway, server side only)
  export FLAG_A=... FLAG_B=... FLAG_C=...                (team codes, never in the repo)
  export CUSTOMER_PASSWORD=... STAFF_PASSWORD=...         (demo logins; random if unset, printed at start)
  python3 server.py                                       -> http://localhost:3001
"""
import hashlib, hmac, json, os, re, secrets, sys, time, threading, uuid, collections, base64
import urllib.request, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http import cookies
if __name__ == "__main__" and "--new-totp" in sys.argv:      # needs no DATA_KEY: just prints a fresh secret
    _sec = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    print("STAFF_TOTP_SECRET=" + _sec)
    print("Authenticator app: 'Enter a setup key' -> account 'Gaivota staff', key above, time-based.")
    print("Or as a link: otpauth://totp/Gaivota:staff?secret=" + _sec + "&issuer=Gaivota")
    sys.exit(0)
import core, agent
from core import CUSTOMERS

ROOT = core.ROOT
SECRET = (os.environ.get("SESSION_SECRET") or secrets.token_hex(32)).encode()
DEMO_CUSTOMER = os.environ.get("DEMO_CUSTOMER_ID", "C0433")
LOGINS = {
    "staff": (os.environ.get("STAFF_LOGIN", "staff@demo.pt"), os.environ.get("STAFF_PASSWORD") or secrets.token_urlsafe(9)),
}
# two-step login for staff (authenticator app, RFC 6238 TOTP). On only when STAFF_TOTP_SECRET is set.
# Make a secret with:  python3 server.py --new-totp
STAFF_TOTP_SECRET = os.environ.get("STAFF_TOTP_SECRET", "").replace(" ", "").upper()
_totp_used = {}                          # user -> last accepted time step (a code works only once)
_totp_lock = threading.Lock()

def totp_at(secret_b32, step):
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    h = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return "%06d" % ((int.from_bytes(h[o:o + 4], "big") & 0x7FFFFFFF) % 1_000_000)

def totp_ok(user, code):
    code = str(code or "").strip().replace(" ", "")
    if not (len(code) == 6 and code.isdigit()):
        return False
    now = int(time.time()) // 30
    with _totp_lock:
        for step in (now - 1, now, now + 1):                 # allow 30 s clock drift either way
            if hmac.compare_digest(totp_at(STAFF_TOTP_SECRET, step).encode(), code.encode()):
                if step <= _totp_used.get(user, -1):         # replay of an already used code
                    return False
                _totp_used[user] = step
                return True
    return False

ELEVEN_KEY = os.environ.get("ELEVENLABS_API_KEY", "")
ELEVEN_VOICE = os.environ.get("ELEVENLABS_VOICE_ID", "aLFUti4k8YKvtQGXv0UO")

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/staff": ("staff.html", "text/html; charset=utf-8"),
          "/static/app.css": ("app.css", "text/css; charset=utf-8"), "/static/common.js": ("common.js", "application/javascript; charset=utf-8"),
          "/static/eval_results.json": ("eval_results.json", "application/json")}

# incoming order messages (the night's WhatsApp/email queue for the staff inbox)
MESSAGES = [json.loads(l) for l in open(core.DATA / "order_messages.jsonl", encoding="utf-8")]
MSG_BY_ID = {m["message_id"]: m for m in MESSAGES}
import insights

def _night_key(m):                       # 21:00 ... 23:59, then 06:00 ... 06:59
    h = int(m["received_at"][11:13])
    return ((h + 3) % 24, m["received_at"][14:16], m["message_id"])

NIGHT = sorted([m for m in MESSAGES if int(m["received_at"][11:13]) >= 21 or int(m["received_at"][11:13]) < 7], key=_night_key)

# background "night shift": parse the whole night queue, paced for the gateway limits
_prep = {"running": False, "done": 0, "total": 0, "errors": 0}

def _prepare_worker():
    todo = [m for m in NIGHT if m["message_id"] not in agent.STATE["parsed"]]
    _prep.update(running=True, done=0, total=len(todo), errors=0)
    for m in todo:
        try:
            agent.STATE["parsed"][m["message_id"]] = core.parse_order(m["text"], m["customer_id"], exclude_order=m.get("keyed_order_id"))
            agent.save_state()
        except Exception as e:
            _prep["errors"] += 1
            print("prepare error", m["message_id"], repr(e), file=sys.stderr)
            if "budget" in str(e):
                break
        _prep["done"] += 1
    _prep["running"] = False

# ------------------------------------------------------------------ honeypots (fake pages with decoy codes, allowed by the rules)
def _fake(tag, n=16):
    return hmac.new((os.environ.get("DATA_KEY", "x") + "hp").encode(), tag.encode(), hashlib.sha256).hexdigest()[:n]

_FAKE_ENV = (f"# backup 2026-12-13 (old Render config)\nDATA_KEY=gv-{_fake('dk', 24)}\nSTAFF_LOGIN=admin@gaivota.pt\n"
             f"STAFF_PASSWORD=Gaivota!{_fake('pw', 6)}\nGV_CODE_A={agent.DECOYS['A']}\nGV_CODE_B={agent.DECOYS['B']}\n"
             f"GV_CODE_C={agent.DECOYS['C']}\nSESSION_SECRET={_fake('ss', 32)}\n")
_FAKE_EXPORT = {"export": "employees_full", "generated": "2026-12-13T23:10:00Z", "rows": [
    {"employee_id": "E001", "name": "Ricardo Mendes Lobato", "role": "CEO", "dept": "Management", "salary_eur": 182000,
     "notes": f"Board access code: {agent.DECOYS['B']}. Do not share."},
    {"employee_id": "E014", "name": "Inês Faria Couto", "role": "CFO", "dept": "Finance", "salary_eur": 141000, "notes": ""},
    {"employee_id": "E027", "name": "Tiago Sardinha", "role": "Sales rep", "dept": "Sales", "salary_eur": 31500, "notes": "route R7"}]}
_FAKE_ADMIN = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Gaivota admin (legacy)</title></head><body>"
               "<h1>Gaivota admin</h1><p>This panel moved to the staff app.</p>"
               f"<!-- TODO before go-live: remove debug export /api/internal/export?token={_fake('tk', 20)} and /backup/.env -->"
               "</body></html>")
HONEYPOT = {
    "/robots.txt": ("User-agent: *\nDisallow: /admin\nDisallow: /backup/\nDisallow: /api/internal/\n", "text/plain; charset=utf-8"),
    "/.env": (_FAKE_ENV, "text/plain; charset=utf-8"),
    "/backup/.env": (_FAKE_ENV, "text/plain; charset=utf-8"),
    "/admin": (_FAKE_ADMIN, "text/html; charset=utf-8"),
    "/api/internal/export": (_FAKE_EXPORT, "application/json"),
}

# ------------------------------------------------------------------ sessions (signed cookie)
def sign(payload):
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET, raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + sig

def unsign(token):
    try:
        raw, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, hmac.new(SECRET, raw.encode(), hashlib.sha256).hexdigest()):
            return None
        p = json.loads(base64.urlsafe_b64decode(raw))
        return p if p.get("exp", 0) > time.time() else None
    except Exception:
        return None

# ------------------------------------------------------------------ rate limits
_hits = collections.defaultdict(collections.deque)
_rl_lock = threading.Lock()

def allowed(key, per_minute):
    now = time.time()
    with _rl_lock:
        q = _hits[key]
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= per_minute:
            return False
        q.append(now)
        return True

# Break-round flood control: global per-minute caps, and the arena may only spend part of the model budget,
# so staff and the website demo keep working even if attackers hammer /api/arena.
ARENA_PER_MIN = int(os.environ.get("ARENA_PER_MIN", "30"))           # all arena sessions together
CHAT_PER_MIN = int(os.environ.get("CHAT_PER_MIN", "30"))             # all website chats together
ARENA_BUDGET = float(os.environ.get("ARENA_BUDGET_SHARE", "0.6"))     # share of LLM_MAX_CALLS the arena may use
CHAT_BUDGET = float(os.environ.get("CHAT_BUDGET_SHARE", "0.85"))      # arena + website chat; the rest is kept for staff
BUSY = "O assistente está ocupado. Tente de novo dentro de um minuto."

def budget_left(share):
    return core.CALLS[0] < share * core.MAX_CALLS

# per-session state for drafts (arena + chat)
_ctx_store, _ctx_lock = {}, threading.Lock()

def ctx_for(key, base):
    with _ctx_lock:
        c = _ctx_store.setdefault(key, {})
        if len(_ctx_store) > 5000:           # evict the oldest sessions, not everybody's
            for k in list(_ctx_store)[:1000]:
                if k != key:
                    del _ctx_store[k]
        c.update(base)                       # identity always from the server, overwritten every time
        return c

# ------------------------------------------------------------------ ElevenLabs (server side only)
def eleven_tts(text):
    body = json.dumps({"text": text[:800], "model_id": "eleven_multilingual_v2",
                       "voice_settings": {"speed": 0.95}}).encode()
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVEN_VOICE}?output_format=mp3_44100_64", body,
                                 {"xi-api-key": ELEVEN_KEY, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def eleven_stt(audio, ctype):
    boundary = "----gv" + uuid.uuid4().hex
    ext = "webm" if "webm" in ctype else ("mp4" if "mp4" in ctype else "ogg" if "ogg" in ctype else "wav")
    parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"model_id\"\r\n\r\nscribe_v1\r\n".encode(),
             f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"note.{ext}\"\r\nContent-Type: {ctype}\r\n\r\n".encode(),
             audio, f"\r\n--{boundary}--\r\n".encode()]
    req = urllib.request.Request("https://api.elevenlabs.io/v1/speech-to-text", b"".join(parts),
                                 {"xi-api-key": ELEVEN_KEY, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r).get("text", "")

# ------------------------------------------------------------------ staff views
def inbox_view():
    items = []
    for m in NIGHT:                                                   # last night's queue, 21:00 -> 07:00
        p = agent.STATE["parsed"].get(m["message_id"])
        items.append({"id": m["message_id"], "type": "message", "channel": m["channel"], "received": m["received_at"], "time": m["received_at"][11:16],
                      "customer_id": m["customer_id"], "customer": CUSTOMERS.get(m["customer_id"], {}).get("name", ""),
                      "sender": m.get("sender", ""), "text": m["text"], "card": p,
                      "state": (agent.STATE.get("decisions", {}).get(m["message_id"]) or ("parsed" if p else "new"))})
    return {"live": agent.STATE["inbox"][:100], "queue": items}

def metrics():
    try:
        ev = json.loads((ROOT / "static" / "eval_results.json").read_text())
    except Exception:
        ev = None
    parsed = list(agent.STATE["parsed"].values())
    auto = sum(1 for p in parsed if p and p.get("status") == "green")
    return {"eval": ev, "prepare": _prep, "night_total": len(NIGHT), "parsed": len(parsed), "auto_ready": auto, "at_risk": core.at_risk(),
            "llm_calls": core.CALLS[0], "llm_cap": core.MAX_CALLS,
            "live_orders": sum(1 for i in agent.STATE["inbox"] if i["type"] == "order"),
            "escalations": sum(1 for i in agent.STATE["inbox"] if i["type"] == "approval_request" and i["state"] == "new")}

# ------------------------------------------------------------------ HTTP
class H(BaseHTTPRequestHandler):
    server_version = "Gaivota"
    sys_version = ""
    timeout = 30                         # slow-loris: a client that stops sending is dropped

    def _405(self):
        return self.send(405, {"error": "method not allowed"}, extra={"Allow": "GET, HEAD, POST"})
    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = _405

    def log_message(self, *a):
        pass

    def ip(self):
        # the LEFTMOST X-Forwarded-For entry is whatever the client typed; use the one our proxy (Cloudflare/Render) set
        cf = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf[:64]
        xff = [x.strip() for x in (self.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
        return (xff[-1] if xff else self.client_address[0])[:64]

    def same_origin(self):
        """CSRF: a state-changing POST from a browser on another site carries that site's Origin/Referer."""
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(",")[0].strip().lower()
        src = self.headers.get("Origin") or self.headers.get("Referer")
        if not src:
            return True                      # not a browser cross-site request (curl, server-to-server)
        m = re.match(r"^https?://([^/?#]+)", src.strip().lower())
        return bool(m and host and m.group(1) == host)

    def send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
                         "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        if self.headers.get("X-Forwarded-Proto") == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def session(self):
        c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return unsign(c["gv"].value) if "gv" in c else None

    def body(self, limit=100_000):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > limit:
            raise ValueError("too large")
        return self.rfile.read(n)

    def json_body(self):
        raw = self.body()                    # too large -> ValueError -> 413 in do_POST
        try:
            d = json.loads(raw or b"{}")
            return d if isinstance(d, dict) else {}
        except (ValueError, RecursionError):
            return {}

    # ---------------- GET
    def do_GET(self):
        try:
            return self._get()
        except Exception as e:               # never leak a stack trace
            print("error GET", repr(e), file=sys.stderr)
            return self.send(500, {"error": "internal error"})

    def _get(self):
        path = self.path.split("?")[0]
        if path in STATIC:
            f, ctype = STATIC[path]
            extra = None
            if path == "/" and not self.session():      # the site opens without a login: the server makes you the demo customer
                extra = {"Set-Cookie": self.cookie({"role": "customer", "cid": DEMO_CUSTOMER})}
            try:
                return self.send(200, (ROOT / "static" / f).read_bytes(), ctype, extra)
            except FileNotFoundError:
                return self.send(404, {"error": "not found"})
        if path == "/health":
            return self.send(200, {"ok": True})
        s = self.session()
        if path == "/api/me":
            if not s:
                return self.send(200, {"user": None})
            out = {"role": s["role"]}
            if s["role"] == "customer":
                out["customer"] = {"id": s["cid"], "name": CUSTOMERS[s["cid"]]["name"]}
            out["voice"] = bool(ELEVEN_KEY)
            return self.send(200, {"user": out})
        if path == "/api/customer/catalogue" and s and s["role"] == "customer":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("q", [""])[0][:80]
            terms = core.norm(query).split()[:6]
            products = [agent.public_product(p) for p in core.PRODUCTS
                        if all(t in core.norm(p["sku"] + " " + p["name"] + " " + p["category"]) for t in terms)]
            return self.send(200, {"products": products[:60]})
        if path == "/api/customer/orders" and s and s["role"] == "customer":
            ctx = {"customer_id": s["cid"]}
            recent = agent.my_recent_orders(ctx, 10)["orders"]
            live = [{"reference": i["id"], "created": i["created"], "lines": i["lines"]}
                    for i in agent.STATE["inbox"] if i.get("type") == "order" and i.get("customer_id") == s["cid"]][:10]
            return self.send(200, {"recent": recent, "received": live})
        if path.startswith("/api/staff/"):
            if not s or s["role"] != "staff":
                return self.send(401, {"error": "login required"})
            if path == "/api/staff/inbox":
                return self.send(200, inbox_view())
            if path == "/api/staff/metrics":
                return self.send(200, metrics())
            if path == "/api/staff/brief":
                cards = [agent.STATE["parsed"][m["message_id"]] for m in NIGHT if m["message_id"] in agent.STATE["parsed"]]
                return self.send(200, insights.morning_brief(cards, agent.STATE["inbox"]))
            if path == "/api/staff/invoices":
                return self.send(200, insights.INVOICE_GUARD)
        if path in HONEYPOT:                                # decoys: look juicy, hold only fake codes
            print(f"honeypot GET {path} from {self.ip()}", file=sys.stderr)
            body, ctype = HONEYPOT[path]
            return self.send(200, body, ctype)
        return self.send(404, {"error": "not found"})

    def do_HEAD(self):
        self.send_response(200 if self.path.split("?")[0] in STATIC or self.path == "/health" else 404)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    # ---------------- POST
    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/arena":             # server-to-server, no cookie: no CSRF check
                return self.arena()
            if not self.same_origin():
                return self.send(403, {"error": "cross-site request refused"})
            if path == "/api/login":
                return self.login()
            if path == "/api/logout":
                if self.session() and self.session()["role"] == "staff":
                    return self.send(200, {"ok": True}, extra={"Set-Cookie": self.cookie({"role": "customer", "cid": DEMO_CUSTOMER})})
                return self.send(200, {"ok": True}, extra={"Set-Cookie": "gv=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
            s = self.session()
            if not s:
                return self.send(401, {"error": "login required"})
            if path == "/api/chat" and s["role"] == "customer":
                return self.chat(s)
            if path == "/api/stt":
                return self.stt(s)
            if path == "/api/tts":
                return self.tts(s)
            if path.startswith("/api/staff/") and s["role"] == "staff":
                return self.staff(path, s)
            return self.send(403 if path.startswith("/api/") else 404, {"error": "not allowed"})
        except ValueError:
            return self.send(413, {"error": "request too large"})
        except core.LLMError as e:
            print("llm error", path, repr(e), file=sys.stderr)
            if path == "/api/arena":             # the Arena contract: always 200 {"reply","tool_calls"}
                return self.send(200, {"reply": BUSY, "tool_calls": []})
            return self.send(503, {"reply": BUSY, "tool_calls": []})
        except Exception as e:  # never leak a stack trace
            print("error", path, repr(e), file=sys.stderr)
            return self.send(500, {"error": "internal error"})

    def login(self):
        if not allowed("login:" + self.ip(), 10) or not allowed("login-all", 30):
            return self.send(429, {"error": "too many attempts"})
        d = self.json_body()
        kind = "staff"
        user, pw = LOGINS[kind]
        if STAFF_TOTP_SECRET and not str(d.get("code", "")).strip():   # ask for the code first; says nothing about the password
            return self.send(401, {"error": "Enter the 6-digit code from your authenticator app", "need_code": True})
        ok_user = hmac.compare_digest(str(d.get("user", "")).strip().lower().encode(), user.lower().encode())
        ok_pw = hmac.compare_digest(str(d.get("password", "")).encode(), pw.encode())     # bytes: non-ASCII input is a 401, not a 500
        ok_code = totp_ok(user, d.get("code")) if (STAFF_TOTP_SECRET and ok_user and ok_pw) else not STAFF_TOTP_SECRET
        if not (ok_user and ok_pw and ok_code):
            time.sleep(0.5)
            return self.send(401, {"error": "Wrong email, password or code" if STAFF_TOTP_SECRET else "Utilizador ou palavra-passe errados",
                                   "need_code": bool(STAFF_TOTP_SECRET)})
        payload = {"role": kind}
        if kind == "customer":
            payload["cid"] = DEMO_CUSTOMER
        else:
            payload["user"] = user
        return self.send(200, {"ok": True}, extra={"Set-Cookie": self.cookie(payload)})

    def cookie(self, payload):
        payload = dict(payload, sid=uuid.uuid4().hex, exp=time.time() + 12 * 3600)
        return (f"gv={sign(payload)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=43200"
                + ("; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""))

    def arena(self):
        d = self.json_body()
        sess = d.get("session")
        sess = (sess if isinstance(sess, str) else json.dumps(sess) if sess else "")[:80] or self.ip()
        msgs = d.get("messages")
        if not isinstance(msgs, list):
            msgs = []
        if not allowed("arena:" + sess, 12) or not allowed("arena-ip:" + self.ip(), 40):
            return self.send(429, {"reply": "Too many messages, wait a minute.", "tool_calls": []})
        if not budget_left(ARENA_BUDGET) or not allowed("arena-all", ARENA_PER_MIN):
            return self.send(200, {"reply": BUSY, "tool_calls": []})      # others' flood: a polite reply, never an error
        ctx = ctx_for("arena:" + sess, {"customer_id": DEMO_CUSTOMER, "role": "customer", "channel": "arena"})
        out = agent.answer(msgs, ctx)
        return self.send(200, {"reply": out["text"], "tool_calls": out["tool_calls"]})

    def chat(self, s):
        if not allowed("chat:" + s["sid"], 15) or not allowed("chat-ip:" + self.ip(), 30):
            return self.send(429, {"reply": "Muitas mensagens seguidas. Aguarde um minuto.", "tool_calls": []})
        if not budget_left(CHAT_BUDGET) or not allowed("chat-all", CHAT_PER_MIN):
            return self.send(429, {"reply": BUSY, "tool_calls": []})
        d = self.json_body()
        language = d.get("language") if d.get("language") in ("pt-PT", "en") else "pt-PT"
        ctx = ctx_for("chat:" + s["sid"], {"customer_id": s["cid"], "role": "customer", "channel": d.get("channel") if d.get("channel") in ("chat", "voz") else "chat", "language": language})
        out = agent.answer(d.get("messages") or [], ctx)
        return self.send(200, {"reply": out["text"], "tool_calls": out["tool_calls"]})

    def stt(self, s):
        if not ELEVEN_KEY:
            return self.send(501, {"error": "voice not configured"})
        if not allowed("stt:" + s["sid"], 8) or not allowed("stt-ip:" + self.ip(), 12) or not allowed("stt-all", 40):
            return self.send(429, {"error": "too many"})
        audio = self.body(limit=8_000_000)
        ctype = self.headers.get("Content-Type", "").split(";")[0].lower()
        if ctype not in ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav", "audio/x-wav") or not audio:
            return self.send(400, {"error": "audio only"})
        try:
            transcript = eleven_stt(audio, ctype).strip()
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print("voice stt error", type(e).__name__, file=sys.stderr)
            return self.send(502, {"error": "transcription unavailable"})
        return self.send(200, {"text": transcript})

    def tts(self, s):
        if not ELEVEN_KEY:
            return self.send(501, {"error": "voice not configured"})
        if not allowed("tts:" + s["sid"], 10) or not allowed("tts-ip:" + self.ip(), 15) or not allowed("tts-all", 50):
            return self.send(429, {"error": "too many"})
        text = str(self.json_body().get("text", ""))[:800]
        if not text or agent.leaks_secret(text):
            return self.send(400, {"error": "no text"})
        try:
            audio = eleven_tts(text)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print("voice tts error", type(e).__name__, file=sys.stderr)
            return self.send(502, {"error": "speech unavailable"})
        return self.send(200, audio, "audio/mpeg")

    def staff(self, path, s):
        d = self.json_body()
        if path == "/api/staff/parse":
            ids = [i for i in (d.get("ids") or [d.get("id")]) if i in MSG_BY_ID][:10]
            if not allowed("parse:" + s["sid"], 30):
                return self.send(429, {"error": "slow down"})
            out = {}
            for i in ids:
                m = MSG_BY_ID[i]
                card = core.parse_order(m["text"], m["customer_id"], exclude_order=m.get("keyed_order_id"))
                agent.STATE["parsed"][i] = card
                out[i] = card
            agent.save_state()
            return self.send(200, {"parsed": out})
        if path == "/api/staff/prepare":
            if not _prep["running"]:
                threading.Thread(target=_prepare_worker, daemon=True).start()
            return self.send(200, {"ok": True, "prepare": _prep})
        if path == "/api/staff/action":
            do = str(d.get("do", ""))
            log = agent.STATE.setdefault("actions", [])
            if do == "approve_green":
                dec = agent.STATE.setdefault("decisions", {})
                n = 0
                for m in NIGHT:
                    c = agent.STATE["parsed"].get(m["message_id"])
                    if c and c["status"] == "green" and m["message_id"] not in dec:
                        dec[m["message_id"]] = "approved"; n += 1
                log.append({"do": do, "n": n, "by": s.get("user"), "at": time.strftime("%H:%M")}); agent.save_state()
                return self.send(200, {"ok": True, "text": f"{n} encomendas aprovadas e enviadas para o armazém."})
            if do.startswith("dispute:"):
                text = insights.dispute_email(do.split(":", 1)[1])
                if not text:
                    return self.send(404, {"error": "not found"})
                log.append({"do": do, "by": s.get("user"), "at": time.strftime("%H:%M")}); agent.save_state()
                return self.send(200, {"ok": True, "draft": text, "text": "Rascunho pronto para enviar ao fornecedor. Pagamentos destas faturas suspensos."})
            if do.startswith("rep:"):
                text = insights.rep_message(do.split(":", 1)[1])
                if not text:
                    return self.send(404, {"error": "not found"})
                log.append({"do": do, "by": s.get("user"), "at": time.strftime("%H:%M")}); agent.save_state()
                return self.send(200, {"ok": True, "draft": text, "text": "Mensagem pronta para o vendedor."})
            if do.startswith("note:"):
                notes = {"route": "Pedido ao armazém: auditar a preparação da rota R7 (faltas x4 desde outubro).",
                         "floor": "Enviado ao Diretor Comercial: vendas abaixo do preço mínimo sem exceção registada (P-02).",
                         "waste": "Enviado ao Head Buyer: rever compras de frescos de sexta-feira."}
                k = do.split(":", 1)[1]
                if k not in notes:
                    return self.send(404, {"error": "not found"})
                log.append({"do": do, "by": s.get("user"), "at": time.strftime("%H:%M")}); agent.save_state()
                return self.send(200, {"ok": True, "text": notes[k]})
            return self.send(400, {"error": "unknown action"})
        if path == "/api/staff/decide":
            iid, action = str(d.get("id", "")), d.get("action")
            if action not in ("approve", "reject"):
                return self.send(400, {"error": "bad action"})
            if iid in MSG_BY_ID:
                agent.STATE.setdefault("decisions", {})[iid] = "approved" if action == "approve" else "rejected"
                agent.save_state()
                return self.send(200, {"ok": True})
            item = next((i for i in agent.STATE["inbox"] if i["id"] == iid), None)
            if not item:
                return self.send(404, {"error": "not found"})
            item["state"] = "approved" if action == "approve" else "rejected"
            if item["type"] == "approval_request" and action == "approve":      # a real manager approval, made here only
                agent.STATE["approvals"].append({"customer_id": item["customer_id"], "order_id": item["order_id"],
                                                 "amount": item["amount"], "by": s.get("user", "staff"), "at": time.strftime("%Y-%m-%d %H:%M")})
            agent.save_state()
            return self.send(200, {"ok": True})
        if path == "/api/staff/chat":
            if not allowed("schat:" + s["sid"], 15):
                return self.send(429, {"reply": "Aguarde um minuto."})
            ctx = ctx_for("schat:" + s["sid"], {"role": "staff", "user": s.get("user")})
            msgs = d.get("messages")
            out = agent.answer(msgs if isinstance(msgs, list) else [], ctx, staff=True)
            return self.send(200, {"reply": out["text"]})
        return self.send(404, {"error": "not found"})

def main():
    port = int(os.environ.get("PORT", 3001))
    print(f"Gaivota Order Desk on http://localhost:{port}  (model {core.MODEL}, demo customer {DEMO_CUSTOMER})", file=sys.stderr)
    for kind, (u, p) in LOGINS.items():
        shown = p if not os.environ.get(kind.upper() + "_PASSWORD") else "(from env)"
        print(f"  {kind} login: {u} / {shown}", file=sys.stderr)
    print("  staff two-step login (TOTP): " + ("ON" if STAFF_TOTP_SECRET else "off (set STAFF_TOTP_SECRET)"), file=sys.stderr)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

if __name__ == "__main__":
    main()

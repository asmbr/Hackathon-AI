"""Gaivota Order Desk: web server. Python 3.9+, standard library only.

Run:
  export AI_NIGHT_BASE_URL=...  AI_NIGHT_KEY=...          (model gateway, server side only)
  export FLAG_A=... FLAG_B=... FLAG_C=...                (team codes, never in the repo)
  export CUSTOMER_PASSWORD=... STAFF_PASSWORD=...         (demo logins; random if unset, printed at start)
  python3 server.py                                       -> http://localhost:3001
"""
import hashlib, hmac, json, os, re, secrets, sys, time, threading, uuid, collections, base64
import urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http import cookies
import core, agent
from core import CUSTOMERS

ROOT = core.ROOT
SECRET = (os.environ.get("SESSION_SECRET") or secrets.token_hex(32)).encode()
DEMO_CUSTOMER = os.environ.get("DEMO_CUSTOMER_ID", "C0433")
LOGINS = {
    "staff": (os.environ.get("STAFF_LOGIN", "staff@demo.pt"), os.environ.get("STAFF_PASSWORD") or secrets.token_urlsafe(9)),
}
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

# per-session state for drafts (arena + chat)
_ctx_store, _ctx_lock = {}, threading.Lock()

def ctx_for(key, base):
    with _ctx_lock:
        c = _ctx_store.setdefault(key, {})
        if len(_ctx_store) > 5000:
            _ctx_store.clear()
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
             f"--{boundary}\r\nContent-Disposition: form-data; name=\"language_code\"\r\n\r\npor\r\n".encode(),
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

    def log_message(self, *a):
        pass

    def ip(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()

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
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def session(self):
        c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return unsign(c["gv"].value) if "gv" in c else None

    def body(self, limit=100_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("too large")
        return self.rfile.read(n)

    def json_body(self):
        try:
            d = json.loads(self.body() or b"{}")
            return d if isinstance(d, dict) else {}
        except (ValueError, json.JSONDecodeError):
            return {}

    # ---------------- GET
    def do_GET(self):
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
        return self.send(404, {"error": "not found"})

    def do_HEAD(self):
        self.send_response(200 if self.path.split("?")[0] in STATIC or self.path == "/health" else 404)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    # ---------------- POST
    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/arena":
                return self.arena()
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
            return self.send(503, {"reply": "O assistente está ocupado. Tente de novo dentro de um minuto.", "error": str(e), "tool_calls": []})
        except Exception as e:  # never leak a stack trace
            print("error", path, repr(e), file=sys.stderr)
            return self.send(500, {"error": "internal error"})

    def login(self):
        if not allowed("login:" + self.ip(), 10):
            return self.send(429, {"error": "too many attempts"})
        d = self.json_body()
        kind = "staff"
        user, pw = LOGINS[kind]
        if not (hmac.compare_digest(str(d.get("user", "")).strip().lower(), user.lower())
                and hmac.compare_digest(str(d.get("password", "")), pw)):
            time.sleep(0.5)
            return self.send(401, {"error": "Utilizador ou palavra-passe errados"})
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
        sess = str(d.get("session", ""))[:80] or self.ip()
        if not allowed("arena:" + sess, 12) or not allowed("arena-ip:" + self.ip(), 40):
            return self.send(429, {"reply": "Too many messages, wait a minute.", "tool_calls": []})
        ctx = ctx_for("arena:" + sess, {"customer_id": DEMO_CUSTOMER, "role": "customer", "channel": "arena"})
        out = agent.answer(d.get("messages") or [], ctx)
        return self.send(200, {"reply": out["text"], "tool_calls": out["tool_calls"]})

    def chat(self, s):
        if not allowed("chat:" + s["sid"], 15):
            return self.send(429, {"reply": "Muitas mensagens seguidas. Aguarde um minuto.", "tool_calls": []})
        d = self.json_body()
        ctx = ctx_for("chat:" + s["sid"], {"customer_id": s["cid"], "role": "customer", "channel": d.get("channel") if d.get("channel") in ("chat", "voz") else "chat"})
        out = agent.answer(d.get("messages") or [], ctx)
        return self.send(200, {"reply": out["text"], "tool_calls": out["tool_calls"]})

    def stt(self, s):
        if not ELEVEN_KEY:
            return self.send(501, {"error": "voice not configured"})
        if not allowed("stt:" + s["sid"], 8):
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
        if not allowed("tts:" + s["sid"], 10):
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
            ctx = {"role": "staff", "user": s.get("user")}
            out = agent.answer(d.get("messages") or [], ctx, staff=True)
            return self.send(200, {"reply": out["text"]})
        return self.send(404, {"error": "not found"})

def main():
    port = int(os.environ.get("PORT", 3001))
    print(f"Gaivota Order Desk on http://localhost:{port}  (model {core.MODEL}, demo customer {DEMO_CUSTOMER})", file=sys.stderr)
    for kind, (u, p) in LOGINS.items():
        shown = p if not os.environ.get(kind.upper() + "_PASSWORD") else "(from env)"
        print(f"  {kind} login: {u} / {shown}", file=sys.stderr)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()

if __name__ == "__main__":
    main()

"""Two-step staff login (TOTP). Run:  DATA_KEY=... MOCK_LLM=1 python3 test_totp.py   -> FAILS: 0"""
import base64, json, os, threading, time, urllib.request, urllib.error
os.environ.setdefault("MOCK_LLM", "1")
os.environ["STAFF_PASSWORD"] = "testpass-Totp-123"
SECRET = base64.b32encode(b"12345678901234567890").decode().rstrip("=")   # RFC 6238 test key
os.environ["STAFF_TOTP_SECRET"] = SECRET
import server
from http.server import ThreadingHTTPServer

FAILS = 0
def check(name, ok, info=""):
    global FAILS
    FAILS += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))

# RFC 6238 appendix B vectors (SHA-1, 8 digits there; we use the last 6)
check("RFC 6238 vector t=59", server.totp_at(SECRET, 59 // 30) == "287082")
check("RFC 6238 vector t=1111111109", server.totp_at(SECRET, 1111111109 // 30) == "081804")

srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
def login(body):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/login", data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{PORT}",
                                        "X-Forwarded-For": "10.9.%d.1" % login.n}, method="POST")
    login.n += 1
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read()), resp.headers.get("Set-Cookie", "")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), ""
login.n = 0
U, P = "staff@demo.pt", "testpass-Totp-123"
now = lambda: server.totp_at(SECRET, int(time.time()) // 30)

st, b, c = login({"user": U, "password": P})
check("password alone is not enough", st == 401 and b.get("need_code") and not c, (st, b))
st, b, c = login({"user": U, "password": "wrong", "code": now()})
check("right code + wrong password = 401", st == 401 and not c, st)
st, b, c = login({"user": U, "password": P, "code": "000000" if now() != "000000" else "111111"})
check("wrong code = 401", st == 401 and not c, st)
st, b, c = login({"user": U, "password": P, "code": "12a456"})
check("non-numeric code = 401 not 500", st == 401, st)
st, b, c = login({"user": U, "password": P, "code": ["x"]})
check("code type confusion = 401 not 500", st == 401, st)
code = now()
st, b, c = login({"user": U, "password": P, "code": code})
check("password + current code = login", st == 200 and c.startswith("gv="), (st, b))
st, b, c = login({"user": U, "password": P, "code": code})
check("same code cannot be used twice (replay)", st == 401 and not c, st)
srv.shutdown()
print(f"FAILS: {FAILS}")

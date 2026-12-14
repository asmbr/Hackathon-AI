"""Encrypts the pack data so it can sit in a PUBLIC repo. Only the server, with DATA_KEY, can read it.

  python3 vault.py lock     # data/*.csv|jsonl -> vault/data.bin   (needs DATA_KEY)
  The server unlocks it in memory/tmp at start (core.py)."""
import hashlib, hmac, io, os, sys, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VAULT = ROOT / "vault" / "data.bin"

def _stream(key, nonce, n):
    out, i = bytearray(), 0
    while len(out) < n:
        out += hashlib.sha256(key + nonce + i.to_bytes(8, "big")).digest()
        i += 1
    return bytes(out[:n])

def _xor(a, b):
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(len(a), "big")

def lock(src: Path, key: bytes):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for f in sorted(src.iterdir()):
            if f.suffix in (".csv", ".jsonl"):
                t.add(f, arcname=f.name)
    plain = buf.getvalue()
    k = hashlib.sha256(key).digest()
    nonce = os.urandom(16)
    ct = _xor(plain, _stream(k, nonce, len(plain)))
    tag = hmac.new(k, nonce + ct, hashlib.sha256).digest()
    VAULT.parent.mkdir(exist_ok=True)
    VAULT.write_bytes(b"GV1" + nonce + tag + ct)

def unlock(key: bytes) -> Path:
    raw = VAULT.read_bytes()
    nonce, tag, ct = raw[3:19], raw[19:51], raw[51:]
    k = hashlib.sha256(key).digest()
    if not hmac.compare_digest(tag, hmac.new(k, nonce + ct, hashlib.sha256).digest()):
        raise SystemExit("DATA_KEY is wrong: cannot unlock vault/data.bin")
    plain = _xor(ct, _stream(k, nonce, len(ct)))
    out = Path(tempfile.mkdtemp(prefix="gv-data-"))
    with tarfile.open(fileobj=io.BytesIO(plain), mode="r:gz") as t:
        for m in t.getmembers():
            if m.isfile() and "/" not in m.name and ".." not in m.name:
                (out / m.name).write_bytes(t.extractfile(m).read())
    return out

if __name__ == "__main__" and sys.argv[1:] == ["lock"]:
    key = os.environ.get("DATA_KEY", "").encode()
    if len(key) < 12:
        raise SystemExit("set DATA_KEY (12+ characters)")
    lock(ROOT / "data", key)
    print("locked ->", VAULT, VAULT.stat().st_size, "bytes")

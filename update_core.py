"""Signed release manifest, offline when no server is configured."""
from __future__ import annotations
import base64,hashlib,json,re,urllib.parse,urllib.request
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from update_public_key import PUBLIC_KEY_HEX

def version(v):
    if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:\.[0-9]{1,6})?",v):raise ValueError("Invalid release version")
    parts=tuple(map(int,v.split(".")))
    return parts+(0,)*(4-len(parts))

def canonical(m):
    return json.dumps({k:m[k] for k in ("version","url","size","sha256")},sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")

def https(url):
    u=urllib.parse.urlsplit(url)
    return u.scheme=="https" and bool(u.hostname) and not u.username and not u.password

def verify(m,current=None,public_key=PUBLIC_KEY_HEX):
    if not isinstance(m,dict) or set(m)!={"version","url","size","sha256","signature"}:raise ValueError("Invalid release manifest")
    v=version(m["version"])
    if not https(m["url"]) or not urllib.parse.urlsplit(m["url"]).path.lower().endswith(".exe"):raise ValueError("Invalid setup URL")
    if type(m["size"]) is not int or not 1<=m["size"]<=4*2**30:raise ValueError("Invalid setup size")
    if not isinstance(m["sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",m["sha256"]):raise ValueError("Invalid setup hash")
    sig=base64.b64decode(m["signature"],validate=True)
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(sig,canonical(m))
    if current is not None and v<=version(current):return None
    return m

def feed(home):
    try:
        d=json.loads((Path(home)/"update_config.json").read_text(encoding="utf-8"))
        url=d.get("manifest_url","")
        return url if url and https(url) else ""
    except (OSError,ValueError,TypeError):return ""

def check(url,current):
    if not url:return None
    if not https(url):raise ValueError("Invalid update server")
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"NeonType/0.9"}),timeout=15) as r:
        if not https(r.geturl()):raise ValueError("Unsafe update redirect")
        b=r.read(65537)
        if len(b)>65536:raise ValueError("Manifest too large")
    return verify(json.loads(b),current)

def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()


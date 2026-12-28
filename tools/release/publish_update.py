"""Create a signed manifest for a future release; not a network uploader."""
import argparse,base64,ctypes as c,json,os
from ctypes import wintypes as w
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from update_core import canonical,verify,sha
class BLOB(c.Structure):
    _fields_=[("cbData",w.DWORD),("pbData",c.POINTER(c.c_ubyte))]
def get_key():
    f=Path(os.environ["LOCALAPPDATA"])/"Neon Type Signing"/"release-key.dpapi"
    b=f.read_bytes();arr=(c.c_ubyte*len(b)).from_buffer_copy(b);inp=BLOB(len(b),arr);out=BLOB()
    if not c.windll.crypt32.CryptUnprotectData(c.byref(inp),None,None,None,None,1,c.byref(out)):raise RuntimeError("Signing key unavailable")
    try:return Ed25519PrivateKey.from_private_bytes(c.string_at(out.pbData,out.cbData))
    finally:
        free=c.windll.kernel32.LocalFree;free.argtypes=[c.c_void_p];free.restype=c.c_void_p;free(c.cast(out.pbData,c.c_void_p))
def main():
    a=argparse.ArgumentParser();a.add_argument("installer",type=Path);a.add_argument("version");a.add_argument("https_url");a.add_argument("output",type=Path);v=a.parse_args()
    m={"version":v.version,"url":v.https_url,"size":v.installer.stat().st_size,"sha256":sha(v.installer)}
    m["signature"]=base64.b64encode(get_key().sign(canonical(m))).decode()
    verify(m);v.output.write_text(json.dumps(m,indent=2),encoding="utf-8")
if __name__=="__main__":main()


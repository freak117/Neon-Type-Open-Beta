from pathlib import Path
import tempfile,hashlib,base64,json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from cryptography.exceptions import InvalidSignature
from update_core import canonical,verify,check,feed,version
from neon_update_worker import backup_app,restore_app,app_parts,stage_existing,discard_stage
def test_updater():
    assert version("0.9.2")==version("0.9.2.0")<version("0.9.2.1")<version("0.9.3")
    k=Ed25519PrivateKey.generate()
    pub=k.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
    m={"version":"0.9.1","url":"https://example.invalid/NeonType_Setup.exe","size":10,"sha256":"0"*64}
    m["signature"]=base64.b64encode(k.sign(canonical(m))).decode()
    assert verify(m,"0.9.0",pub)==m
    assert verify(m,"0.9.1",pub) is None
    tampered=dict(m,sha256="1"*64)
    try:verify(tampered,"0.9.0",pub)
    except InvalidSignature:pass
    else:raise AssertionError("Modified manifest accepted")
    try:verify(dict(m,url="http://example.invalid/x.exe"),"0.9.0",pub)
    except ValueError:pass
    else:raise AssertionError("HTTP accepted")
    assert check("","0.9.0") is None
    with tempfile.TemporaryDirectory() as d:
        r=Path(d)/"app";r.mkdir();(r/"NeonType.exe").write_bytes(b"old exe")
        (r/"_internal").mkdir();(r/"_internal"/"app.dat").write_bytes(b"old data")
        (r/"project.json").write_bytes(b"untouched")
        backups=Path(d)/"backups";b=backup_app(r,backups,"0.9.0")
        assert not (b/"project.json").exists()
        stage=stage_existing(r);assert not (r/"_internal").exists()
        (r/"NeonType.exe").write_bytes(b"broken new");(r/"_internal").mkdir();(r/"_internal"/"app.dat").write_bytes(b"new")
        restore_app(r,b);discard_stage(r,stage)
        assert (r/"NeonType.exe").read_bytes()==b"old exe"
        assert (r/"_internal"/"app.dat").read_bytes()==b"old data"
        assert (r/"project.json").read_bytes()==b"untouched"
    print("Updater: signed manifest, newer version, tamper rejection, HTTPS validation, disconnected mode, backup and rollback, project preserved OK")
if __name__=="__main__":test_updater()


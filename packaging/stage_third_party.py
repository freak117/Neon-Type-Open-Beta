"""Stage the reviewed (non-executable) third-party notices beside the built EXE."""
from hashlib import file_digest
from pathlib import Path, PurePosixPath
from shutil import copyfile


def _sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def stage_notices(packaging, dist):
    packaging, dist = Path(packaging).resolve(), Path(dist).resolve()
    if not (dist / 'NeonType.exe').is_file():
        raise ValueError(f'No collected NeonType.exe at {dist}')
    expected = {}
    for row in (packaging / 'THIRD_PARTY_SHA256SUMS.txt').read_text('utf-8-sig').splitlines():
        digest, raw = row.split('  ', 1)
        p = PurePosixPath(raw)
        if (len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest)
                or len(p.parts) < 2 or p.parts[0] != 'ThirdParty'
                or '..' in p.parts or ':' in raw or chr(92) in raw or raw != p.as_posix()
                or raw in expected):
            raise ValueError(f'Invalid ThirdParty manifest entry: {raw!r}')
        expected[raw] = digest
    if 'ThirdParty/THIRD_PARTY_NOTICES.md' not in expected:
        raise ValueError('ThirdParty manifest lacks the main notice')
    def paths(root):
        return {f.relative_to(root).as_posix() for f in (root / 'ThirdParty').rglob('*') if f.is_file()}
    if paths(packaging) != expected.keys():
        raise ValueError('Reviewed files do not match the ThirdParty source manifest')
    if paths(dist) - expected.keys():
        raise ValueError('Unexpected ThirdParty files already in distribution; use a clean build directory')
    for rel, digest in expected.items():
        src, dst = packaging / rel, dist / rel
        if not src.resolve().is_relative_to(packaging / 'ThirdParty') or not dst.resolve().is_relative_to(dist / 'ThirdParty'):
            raise ValueError(f'Path outside ThirdParty: {rel}')
        if _sha(src) != digest:
            raise ValueError(f'Notice source differs from reviewed bytes: {rel}')
        dst.parent.mkdir(parents=True, exist_ok=True)
        copyfile(src, dst)
        if _sha(dst) != digest:
            raise OSError(f'Notice copy verification failed: {rel}')

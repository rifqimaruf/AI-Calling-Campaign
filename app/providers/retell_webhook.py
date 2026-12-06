import hashlib
import hmac
import re


def valid_signature(body: bytes, signature: str, key: str, now_ms: int) -> bool:
    match = re.fullmatch(r"v=([0-9]{1,16}),d=([a-fA-F0-9]{64})", signature)
    if not key or match is None:
        return False
    timestamp, digest = match.groups()
    if abs(now_ms - int(timestamp)) > 300_000:
        return False
    expected = hmac.new(key.encode(), body + timestamp.encode("ascii"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, digest.lower())

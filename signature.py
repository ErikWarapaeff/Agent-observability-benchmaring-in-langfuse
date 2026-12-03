import hashlib
import hmac


def verify_langfuse_signature(raw_body: str, signature_header: str, secret: str) -> bool:
    try:
        timestamp_pair, signature_pair = signature_header.split(",", 1)
    except ValueError:
        return False
    if "=" not in timestamp_pair or "=" not in signature_pair:
        return False
    timestamp = timestamp_pair.split("=", 1)[1]
    received = signature_pair.split("=", 1)[1]
    message = f"{timestamp}.{raw_body}".encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    try:
        return hmac.compare_digest(bytes.fromhex(received), bytes.fromhex(expected))
    except ValueError:
        return False

import hashlib
import hmac
import os
import time
from urllib.parse import urlencode
from urllib.parse import urlsplit

REVIEW_ACTIONS = frozenset({"approve", "reject"})


def _secret() -> bytes:
    secret = os.environ.get("REVIEW_LINK_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("REVIEW_LINK_SECRET must contain at least 32 characters")
    return secret.encode("utf-8")


def signature(episode_id: str, action: str, expires: int) -> str:
    if action not in REVIEW_ACTIONS:
        raise ValueError("Unsupported review action")
    message = f"{episode_id}\n{action}\n{expires}".encode("utf-8")
    return hmac.new(_secret(), message, hashlib.sha256).hexdigest()


def verify(
    episode_id: str,
    action: str,
    expires: int,
    supplied_signature: str,
    *,
    now: int | None = None,
) -> None:
    current_time = int(time.time()) if now is None else now
    if expires <= current_time:
        raise ValueError("Review link expired")
    expected = signature(episode_id, action, expires)
    if not hmac.compare_digest(expected, supplied_signature):
        raise ValueError("Invalid review link")


def create_review_url(episode_id: str, action: str) -> str:
    base_url = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    parsed_base = urlsplit(base_url)
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed_base.hostname
        or parsed_base.query
        or parsed_base.fragment
        or (
            parsed_base.scheme != "https"
            and not (
                parsed_base.scheme == "http"
                and parsed_base.hostname.lower() in local_hosts
            )
        )
    ):
        raise RuntimeError("PUBLIC_BASE_URL must be an HTTPS URL (HTTP allowed locally)")
    ttl = int(os.environ.get("REVIEW_LINK_TTL_SECONDS", "604800"))
    if ttl <= 0:
        raise RuntimeError("REVIEW_LINK_TTL_SECONDS must be positive")
    expires = int(time.time()) + ttl
    signed = signature(episode_id, action, expires)
    query = urlencode({"action": action, "expires": expires, "signature": signed})
    return f"{base_url}/review/{episode_id}?{query}"

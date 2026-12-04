"""
Security Utilities — Open-Redirect Prevention & Request Safety Helpers (Phase 11).
"""

from typing import Optional
from urllib.parse import urljoin, urlsplit


def is_safe_redirect_url(
    target: Optional[str],
    host_url: Optional[str] = None,
    allowed_prefixes: tuple[str, ...] = (),
) -> bool:
    """
    Validate that `target` is a local, relative application path free of open-redirect
    bypass tricks (protocol-relative `//host`, backslashes `/\\host`, external schemes).
    """
    if not target:
        return False

    cleaned = target.strip()
    if not cleaned or any(ord(ch) < 32 for ch in cleaned):
        return False

    # Block protocol-relative (`//evil.com`) and backslash normalization (`/\\evil.com`)
    if not cleaned.startswith("/") or cleaned.startswith("//") or "\\" in cleaned:
        return False

    parsed = urlsplit(cleaned)
    if parsed.scheme or parsed.netloc:
        return False

    if host_url:
        ref = urlsplit(host_url)
        test = urlsplit(urljoin(host_url, cleaned))
        if test.scheme not in ("http", "https") or test.netloc != ref.netloc:
            return False

    if allowed_prefixes:
        return any(cleaned.startswith(prefix) for prefix in allowed_prefixes)

    return True

"""issues.fingerprint -- the key that ties the "same problem" across versions.

Shared contract: tasks.issue_fingerprint (C-03 / C-10) must be filled with exactly this value so a re-scan
attaches to the existing task. One fingerprint = one rule on one page (same unit as the frontend's issue id).
"""
import hashlib

from projects.urlnorm import page_key


def fingerprint(rule_id: str, page_url: str) -> str:
    """64-char sha256 hex (fits VARCHAR(64)). Same rule + same page (path and query) -> same value."""
    return hashlib.sha256(f'{rule_id}\n{page_key(page_url)}'.encode()).hexdigest()

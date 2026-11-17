"""Where scan files (screenshots, page copies) live: under MEDIA_ROOT (default <backend>/media, git-ignored).

The DB stores paths *relative* to that folder; nothing outside it can be reached through them.
"""
from pathlib import Path

from django.conf import settings


def media_root() -> Path:
    # MEDIA_ROOT defaults to '' in Django, so `or` picks our fallback without touching settings.py
    return Path(getattr(settings, 'MEDIA_ROOT', None) or settings.BASE_DIR / 'media')


def resolve(relative: str) -> Path | None:
    """Absolute path for a stored relative path, or None when it would point outside MEDIA_ROOT."""
    root = media_root().resolve()
    path = (root / relative).resolve()
    return path if path.is_relative_to(root) else None

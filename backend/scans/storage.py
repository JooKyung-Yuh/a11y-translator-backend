"""Where scan files (screenshots, page copies) live: under MEDIA_ROOT (default <backend>/media, git-ignored).

The DB stores paths *relative* to that folder; nothing outside it can be reached through them.
"""
import shutil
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


def save_screenshot(scan_id: int, data: bytes) -> str:
    """Writes the PNG and returns its path relative to MEDIA_ROOT (what scans.screenshot_url stores)."""
    relative = f'scans/{scan_id}/screenshot.png'
    path = media_root() / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix('.tmp')
    partial.write_bytes(data)
    partial.replace(path)  # readers never see a half-written file
    return relative


def save_snapshot(scan_id: int, source: Path) -> str:
    """Copies the recorded page copy (HAR zip) next to the screenshot; returns the relative path for scans.snapshot_url."""
    relative = f'scans/{scan_id}/snapshot.zip'
    path = media_root() / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix('.tmp')
    shutil.copyfile(source, partial)
    partial.replace(path)
    return relative


def delete(relative: str) -> None:
    path = resolve(relative)
    if path is not None:
        path.unlink(missing_ok=True)

"""Images attached to a chat turn, in the shape each engine needs.

Only the newest user message carries image data; history stays plain text so nothing heavy is resent on later turns.
API engines get the bytes (base64), CLI engines get absolute paths: Claude Code opens them with its Read tool and
Codex takes them with ``--image``.
"""
from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass

from agentx.brain.vault import Vault

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
MAX_IMAGES = 4
MAX_BYTES = 5 * 1024 * 1024  # vendors reject bigger images


@dataclass
class Image:
    path: str      # brain-relative, as the owner sees it
    abs_path: str
    mime: str
    b64: str

    @property
    def data_url(self) -> str:
        return f"data:{self.mime};base64,{self.b64}"


def is_image(path: str) -> bool:
    return path.lower().endswith(IMAGE_EXTS)


def load_images(vault: Vault, paths: list[str]) -> tuple[list[Image], list[str]]:
    """Returns (images, skipped notes). Paths outside the brain raise through ``Vault.resolve``."""
    images: list[Image] = []
    skipped: list[str] = []
    for rel in [p for p in paths if is_image(p)]:
        if len(images) >= MAX_IMAGES:
            skipped.append(f"{rel} (quá {MAX_IMAGES} ảnh mỗi lượt)")
            continue
        p = vault.resolve(rel)
        if not p.is_file():
            skipped.append(f"{rel} (không tìm thấy)")
            continue
        if p.stat().st_size > MAX_BYTES:
            skipped.append(f"{rel} (lớn hơn 5 MB)")
            continue
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        images.append(Image(rel, str(p), mime, base64.b64encode(p.read_bytes()).decode()))
    return images, skipped

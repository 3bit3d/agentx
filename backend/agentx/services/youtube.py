"""YouTube captions as text, so the assistant can summarise a video or write a post from it.

The web player's caption links now need a proof-of-origin token, so the captions come from the same player API
the Android app uses. Only youtube.com is contacted.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from agentx.core.errors import AppError

PLAYER = "https://www.youtube.com/youtubei/v1/player"
CLIENT = {"clientName": "ANDROID", "clientVersion": "20.10.38", "androidSdkVersion": 34}
UA = "com.google.android.youtube/20.10.38 (Linux; U; Android 14)"
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
MAX_CHARS = 60_000


def video_id(url: str) -> str:
    """The 11-character id from any usual YouTube link (watch, youtu.be, shorts, embed, live) or a bare id."""
    url = url.strip()
    if ID.match(url):
        return url
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/|v/)|youtu\.be/)([A-Za-z0-9_-]{11})", url)
    if not m:
        raise AppError("Không nhận ra link YouTube")
    return m.group(1)


def pick_track(tracks: list[dict[str, Any]], lang: str = "") -> dict[str, Any] | None:
    """Prefer the asked language, then Vietnamese, then English; a written track before an automatic one."""
    order = [x for x in (lang, "vi", "en") if x]
    for want in order:
        for auto in (False, True):
            for t in tracks:
                code = str(t.get("languageCode", ""))
                if (code == want or code.startswith(want + "-")) and (t.get("kind") == "asr") == auto:
                    return t
    return tracks[0] if tracks else None


def _fmt_time(ms: int) -> str:
    s = ms // 1000
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def lines_from_json3(data: dict[str, Any], every_ms: int = 30_000) -> str:
    """Caption events joined into paragraphs, with a time mark about every 30 seconds."""
    out: list[str] = []
    buf: list[str] = []
    mark = None
    for ev in data.get("events") or []:
        text = "".join(seg.get("utf8", "") for seg in ev.get("segs") or []).replace("\n", " ").strip()
        if not text:
            continue
        t = int(ev.get("tStartMs") or 0)
        if mark is None:
            mark = t
        elif t - mark >= every_ms and buf:
            out.append(f"[{_fmt_time(mark)}] " + " ".join(buf))
            buf, mark = [], t
        buf.append(text)
    if buf:
        out.append(f"[{_fmt_time(mark or 0)}] " + " ".join(buf))
    return "\n".join(out)


async def transcript(url: str, lang: str = "") -> str:
    vid = video_id(url)
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": UA}) as client:
        try:
            r = await client.post(PLAYER, json={"context": {"client": {**CLIENT, "hl": lang or "vi"}}, "videoId": vid})
            player = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AppError(f"Không mở được video YouTube: {exc}") from exc
        status = (player.get("playabilityStatus") or {})
        if status.get("status") not in ("OK", None):
            raise AppError(f"YouTube không cho xem video này: {status.get('reason') or status.get('status')}")
        info = player.get("videoDetails") or {}
        tracks = ((player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}).get("captionTracks") or []
        track = pick_track(tracks, lang)
        head = (f"Video: {info.get('title', vid)}\nKênh: {info.get('author', '')}\n"
                f"Thời lượng: {_fmt_time(int(info.get('lengthSeconds') or 0) * 1000)}\nLink: https://youtu.be/{vid}\n")
        if not track:
            desc = (info.get("shortDescription") or "").strip()
            return head + "\n(Video không có phụ đề.)" + (f"\n\nMô tả video:\n{desc[:4000]}" if desc else "")
        base = re.sub(r"&fmt=[^&]*", "", track["baseUrl"])
        try:
            data = (await client.get(base + "&fmt=json3")).json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AppError(f"Không tải được phụ đề: {exc}") from exc
    kind = "tự động" if track.get("kind") == "asr" else "do người viết"
    text = lines_from_json3(data)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n[… đã cắt phần còn lại của phụ đề]"
    langs = ", ".join(sorted({str(t.get("languageCode")) for t in tracks}))
    return head + f"Phụ đề: {track.get('languageCode')} ({kind}); có sẵn: {langs}\n\n{text}"

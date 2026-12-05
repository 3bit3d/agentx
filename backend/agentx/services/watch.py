"""Page watch: check a public web page every so often and tell the owner when it changes, when a phrase appears,
or when a price drops below a number. Plain HTTP (no browser), no AI needed.

Fetching refuses private and local addresses at every redirect, so a watch cannot be pointed at the owner's router
or at AgentX itself.
"""
from __future__ import annotations

import difflib
import ipaddress
import re
import socket
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlparse

import httpx

from agentx.core.errors import AppError, NotFound

if TYPE_CHECKING:
    from agentx.container import Container

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 4
MAX_FAILS = 5
MIN_INTERVAL, MAX_INTERVAL = 5, 7 * 24 * 60
MODES = ("change", "contains", "below")


class FetchError(Exception):
    pass


def is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return bool(infos)


def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg|template|head).*?</\1>", " ", html)
    html = re.sub(r"(?is)<!--.*?-->", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>|</div>|</tr>|</section>|</article>", "\n", html)
    text = re.sub(r"<[^>]+>", " ", html)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'")):
        text = text.replace(a, b)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


async def safe_get(url: str, timeout: float = 30) -> tuple[int, str, str]:
    """GET a public http(s) page, following redirects by hand so every hop is checked. Returns (status, type, text)."""
    for _ in range(MAX_REDIRECTS + 1):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise FetchError("Chỉ theo dõi được địa chỉ http(s)")
        if u.port not in (None, 80, 443):
            raise FetchError("Chỉ cổng 80 và 443")
        if not is_public_host(u.hostname):
            raise FetchError("Địa chỉ trong mạng nội bộ hoặc không phân giải được")
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False,
                                     headers={"User-Agent": "Mozilla/5.0 (AgentX page watch)",
                                              "Accept-Language": "vi,en;q=0.8"}) as client:
            async with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                body = b""
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                ctype = r.headers.get("content-type", "")
                return r.status_code, ctype, body.decode(r.encoding or "utf-8", "replace")
    raise FetchError("Chuyển hướng quá nhiều lần")


def page_text(ctype: str, body: str) -> str:
    text = html_to_text(body) if "html" in ctype or body.lstrip()[:15].lower().startswith(("<!doctype", "<html")) else body
    return "\n".join(text.splitlines()[:3000])


# relative times and counters that change on every load and are not news
NOISE = re.compile(r"(\d+\s*(giây|phút|giờ|ngày|seconds?|minutes?|hours?|days?)\s*(trước|ago))|"
                   r"(vừa xong|just now)", re.IGNORECASE)


def normalise(text: str) -> str:
    return "\n".join(NOISE.sub("", ln).strip() for ln in text.splitlines())


def parse_price(text: str) -> float | None:
    """The first price-looking number: 1.299.000đ, 1,299,000 VND, $12.99, 12,5 triệu."""
    m = re.search(r"(\d{1,3}(?:[.,\s]\d{3})+|\d+)(?:([.,])(\d{1,2}))?\s*(triệu|tr|k|nghìn|đ|₫|vnd|usd|\$)?", text,
                  re.IGNORECASE)
    if not m:
        return None
    whole = re.sub(r"[.,\s]", "", m.group(1))
    value = float(whole + ("." + m.group(3) if m.group(3) else ""))
    unit = (m.group(4) or "").lower()
    if unit in ("triệu", "tr"):
        value *= 1_000_000
    elif unit in ("k", "nghìn"):
        value *= 1_000
    return value


def diff_summary(old: str, new: str, limit: int = 12) -> str:
    added = [ln[1:].strip() for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
             if ln.startswith("+") and not ln.startswith("+++") and ln[1:].strip()]
    removed = [ln[1:].strip() for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
               if ln.startswith("-") and not ln.startswith("---") and ln[1:].strip()]
    out = [f"+ {x[:200]}" for x in added[:limit]] + [f"− {x[:200]}" for x in removed[:max(0, limit - len(added[:limit]))]]
    more = len(added) + len(removed) - len(out)
    return "\n".join(out) + (f"\n… và {more} dòng khác" if more > 0 else "")


class WatchService:
    def __init__(self, c: "Container") -> None:
        self.c = c
        self._running: set[int] = set()

    def list(self) -> list[dict[str, Any]]:
        rows = self.c.db.query("SELECT * FROM watches ORDER BY id DESC")
        for r in rows:
            r["enabled"] = bool(r["enabled"])
            r["preview"] = r.pop("last_text")[:400]
        return rows

    def get(self, wid: int) -> dict[str, Any] | None:
        return self.c.db.one("SELECT * FROM watches WHERE id=?", (wid,))

    def create(self, name: str, url: str, mode: str = "change", target: str = "", interval_min: int = 60) -> dict:
        self._validate(url, mode, target)
        wid = self.c.db.execute(
            "INSERT INTO watches(name, url, mode, target, interval_min, created_at) VALUES(?,?,?,?,?,?)",
            (name.strip() or urlparse(url).hostname or url, url.strip(), mode, target.strip(),
             max(MIN_INTERVAL, min(MAX_INTERVAL, int(interval_min))), time.time()))
        self.c.bus.publish("watches.changed", {"id": wid})
        return self.get(wid) or {}

    def update(self, wid: int, **f: Any) -> dict:
        w = self.get(wid)
        if not w:
            raise NotFound("Không tìm thấy")
        merged = {**w, **{k: v for k, v in f.items() if v is not None}}
        self._validate(merged["url"], merged["mode"], merged["target"])
        reset = merged["url"] != w["url"] or merged["mode"] != w["mode"] or merged["target"] != w["target"]
        self.c.db.execute(
            "UPDATE watches SET name=?, url=?, mode=?, target=?, interval_min=?, enabled=?, fails=?, next_check_at=?"
            + (", last_text='', last_value=NULL, matched=0" if reset else "") + " WHERE id=?",
            (merged["name"], merged["url"], merged["mode"], merged["target"],
             max(MIN_INTERVAL, min(MAX_INTERVAL, int(merged["interval_min"]))), int(bool(merged["enabled"])),
             0 if f.get("enabled") else merged["fails"], 0 if reset or f.get("enabled") else merged["next_check_at"], wid))
        self.c.bus.publish("watches.changed", {"id": wid})
        return self.get(wid) or {}

    def delete(self, wid: int) -> None:
        self.c.db.execute("DELETE FROM watches WHERE id=?", (wid,))
        self.c.bus.publish("watches.changed", {"id": wid})

    @staticmethod
    def _validate(url: str, mode: str, target: str) -> None:
        u = urlparse(url.strip())
        if u.scheme not in ("http", "https") or not u.hostname:
            raise AppError("Địa chỉ phải bắt đầu bằng http:// hoặc https://")
        if mode not in MODES:
            raise AppError("Kiểu theo dõi không hợp lệ")
        if mode == "contains" and not target.strip():
            raise AppError("Cần cụm từ cần chờ")
        if mode == "below" and parse_price(target) is None:
            raise AppError("Cần một con số, ví dụ 1.500.000")

    async def tick(self) -> None:
        now = time.time()
        for w in self.c.db.query("SELECT * FROM watches WHERE enabled=1 AND next_check_at<=?", (now,)):
            if w["id"] not in self._running:
                await self.check(w["id"])

    async def check(self, wid: int) -> dict[str, Any]:
        """Fetch once, compare with the last visit, notify on news. Returns what happened."""
        w = self.get(wid)
        if not w or wid in self._running:
            return {"status": "busy"}
        self._running.add(wid)
        now = time.time()
        try:
            try:
                status, ctype, body = await safe_get(w["url"])
                if status >= 400:
                    raise FetchError(f"HTTP {status}")
            except (FetchError, httpx.HTTPError) as exc:
                fails = w["fails"] + 1
                backoff = min(60, 2 ** fails) * 60
                pause = fails >= MAX_FAILS
                self.c.db.execute("UPDATE watches SET fails=?, last_status=?, last_checked_at=?, next_check_at=?, "
                                  "enabled=? WHERE id=?", (fails, f"Lỗi: {exc}"[:300], now,
                                                           now + max(backoff, w["interval_min"] * 60 if pause else backoff),
                                                           0 if pause else 1, wid))
                if pause:
                    await self.c.push("watch", f"Đã tạm dừng theo dõi “{w['name']}”",
                                      f"Lỗi {MAX_FAILS} lần liền: {exc}", "/tasks?tab=watches")
                self.c.bus.publish("watches.changed", {"id": wid})
                return {"status": "error", "error": str(exc)}
            text = normalise(page_text(ctype, body))
            result = self._compare(w, text)
            self.c.db.execute(
                "UPDATE watches SET last_text=?, last_value=?, last_checked_at=?, next_check_at=?, fails=0, last_status=?, "
                "matched=?" + (", last_change_at=?" if result["notify"] else "") + " WHERE id=?",
                (text[:200_000], result.get("value"), now, now + w["interval_min"] * 60, result["status"],
                 int(result.get("matched", w["matched"])), *([now] if result["notify"] else []), wid))
            if result["notify"]:
                await self.c.push("watch", result["title"], f"{result['body']}\n\n{w['url']}", "/tasks?tab=watches")
            self.c.bus.publish("watches.changed", {"id": wid})
            return result
        finally:
            self._running.discard(wid)

    @staticmethod
    def _compare(w: dict[str, Any], text: str) -> dict[str, Any]:
        first = not w["last_text"] and w["last_checked_at"] is None
        if w["mode"] == "contains":
            found = w["target"].lower() in text.lower()
            # tell once when it appears; it has to disappear before it is told again
            notify = found and not w["matched"]
            return {"status": "Đã thấy cụm từ" if found else "Chưa thấy cụm từ", "matched": found, "notify": notify,
                    "title": f"“{w['name']}”: đã có “{w['target']}”",
                    "body": next((ln for ln in text.splitlines() if w["target"].lower() in ln.lower()), "")[:400]}
        if w["mode"] == "below":
            limit = parse_price(w["target"]) or 0
            value = None
            for ln in text.splitlines():
                if re.search(r"\d", ln) and re.search(r"(đ|₫|vnd|usd|\$|giá|price|triệu)", ln, re.IGNORECASE):
                    value = parse_price(ln)
                    if value:
                        break
            if value is None:
                return {"status": "Không tìm thấy giá trên trang", "notify": False, "value": None}
            below = value <= limit
            return {"status": f"Giá hiện tại {value:,.0f}".replace(",", "."), "value": value, "matched": below,
                    "notify": below and not w["matched"], "title": f"“{w['name']}”: giá còn {value:,.0f}".replace(",", "."),
                    "body": f"Dưới mức bạn đặt ({limit:,.0f}).".replace(",", ".")}
        if first:
            return {"status": "Đã ghi lại lần đầu", "notify": False}
        if text == w["last_text"]:
            return {"status": "Không đổi", "notify": False}
        summary = diff_summary(w["last_text"], text)
        if not summary.strip():
            return {"status": "Không đổi", "notify": False}
        return {"status": "Có thay đổi", "notify": True, "title": f"“{w['name']}” vừa thay đổi", "body": summary}

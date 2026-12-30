"""B 站接口客户端（WBI 签名 / 节流 / 风控分类），照搬 kedaibiao 的规则。

关键常量全部来自 ref/kedaibiao/src/shared/bili.ts：
- 全局串行、两次请求间隔 >= 700ms
- 风控码 -352 / -412 / -509 / -799 / HTTP 412 -> BiliError(kind="risk")
- 字幕只对登录用户返回；匿名看到的是空列表，不是"没有字幕"
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from urllib.parse import quote

import requests

API = "https://api.bilibili.com"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MIN_INTERVAL = 0.7
WBI_TTL = 3600
RISK_CODES = {-352, -412, -509, -799}
ARCHIVE_PAGE_SIZE = 50

MIXIN_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
    61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
    36, 20, 34, 44, 52,
]
FORBIDDEN = str.maketrans("", "", "!'()*")

KB_ROOT = Path(__file__).resolve().parent.parent
SECRETS = KB_ROOT / ".secrets" / "bili.json"

_throttle_lock = threading.Lock()
_last_call = 0.0


def _throttle() -> None:
    global _last_call
    with _throttle_lock:
        wait = _last_call + MIN_INTERVAL - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


class BiliError(Exception):
    """kind: no_subtitle | need_login | risk | fetch | not_logged_in"""

    def __init__(self, message: str, kind: str = "fetch"):
        super().__init__(message)
        self.kind = kind


def wbi_key_from_url(url: str) -> str:
    return url.rsplit("/", 1)[-1].split(".")[0]


def mixin_key(img_key: str, sub_key: str) -> str:
    raw = img_key + sub_key
    return "".join(raw[i] for i in MIXIN_TAB)[:32]


def sign_query(params: dict, mixin: str, wts: int | None = None) -> str:
    wts = int(wts if wts is not None else time.time())
    allp = {"wts": str(wts)}
    for k, v in params.items():
        allp[k] = str(v).translate(FORBIDDEN)
    qs = "&".join(f"{quote(k, safe='')}={quote(allp[k], safe='')}" for k in sorted(allp))
    rid = hashlib.md5((qs + mixin).encode("utf-8")).hexdigest()
    return f"{qs}&w_rid={rid}"


class BiliClient:
    def __init__(self, secrets_path: Path | None = None):
        self.secrets_path = Path(secrets_path) if secrets_path else SECRETS
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Referer": "https://www.bilibili.com/"})
        self._mixin: str | None = None
        self._mixin_at = 0.0
        self._load_cookies()

    # ---------- 凭据 ----------
    def _load_cookies(self) -> None:
        if not self.secrets_path.exists():
            return
        try:
            data = json.loads(self.secrets_path.read_text(encoding="utf-8"))
        except Exception:
            return
        for k, v in (data.get("cookies") or {}).items():
            self.s.cookies.set(k, v, domain=".bilibili.com", path="/")

    def logged_in(self) -> bool:
        return bool(self.s.cookies.get("SESSDATA"))

    # ---------- HTTP ----------
    def _get(self, path: str, params: dict | None = None, *, signed: bool = False,
             allow: tuple = (), base: str = API, timeout: int = 20) -> dict:
        params = params or {}
        if signed:
            qs = sign_query(params, self._get_mixin())
            url = f"{base}{path}?{qs}"
        elif params:
            qs = "&".join(f"{quote(str(k), safe='')}={quote(str(v), safe='')}" for k, v in params.items())
            url = f"{base}{path}?{qs}"
        else:
            url = f"{base}{path}"

        _throttle()
        try:
            r = self.s.get(url, timeout=timeout)
        except requests.RequestException as e:
            raise BiliError(f"连接 B 站失败: {e}", "fetch")
        if r.status_code == 412:
            raise BiliError("B 站风控限流（HTTP 412），暂停后再试", "risk")
        if r.status_code != 200:
            raise BiliError(f"B 站接口返回 HTTP {r.status_code}", "fetch")
        try:
            body = r.json()
        except ValueError:
            raise BiliError("B 站接口返回非 JSON", "fetch")
        code = body.get("code")
        if code in RISK_CODES:
            raise BiliError(f"B 站风控限流（{code}），暂停后再试", "risk")
        if code != 0 and code not in allow:
            raise BiliError(body.get("message") or f"B 站接口返回 {code}", "fetch")
        return body.get("data") or {}

    def _get_mixin(self) -> str:
        if self._mixin and time.time() - self._mixin_at < WBI_TTL:
            return self._mixin
        nav = self._get("/x/web-interface/nav", allow=(-101,))
        img = wbi_key_from_url(nav["wbi_img"]["img_url"])
        sub = wbi_key_from_url(nav["wbi_img"]["sub_url"])
        self._mixin = mixin_key(img, sub)
        self._mixin_at = time.time()
        return self._mixin

    # ---------- 业务接口 ----------
    def nav(self) -> dict:
        return self._get("/x/web-interface/nav", allow=(-101,))

    def view(self, bvid: str) -> dict:
        return self._get("/x/web-interface/view", {"bvid": bvid})

    def player(self, bvid: str, cid: int) -> dict:
        return self._get("/x/player/wbi/v2", {"bvid": bvid, "cid": cid}, signed=True)

    def subtitle_tracks(self, bvid: str, cid: int) -> tuple[list, int]:
        """返回 (tracks, login_mid)。匿名时 tracks 恒为空。"""
        p = self.player(bvid, cid)
        tracks = ((p.get("subtitle") or {}).get("subtitles")) or []
        return tracks, int(p.get("login_mid") or 0)

    def download_subtitle(self, subtitle_url: str) -> list:
        """字幕 CDN 不需要 cookie（ACAO:*），auth_key 有时效，现取现下。"""
        if subtitle_url.startswith("//"):
            subtitle_url = "https:" + subtitle_url
        elif subtitle_url.startswith("http://"):
            subtitle_url = "https://" + subtitle_url[len("http://"):]
        _throttle()
        r = requests.get(subtitle_url, headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"}, timeout=30)
        if r.status_code != 200:
            raise BiliError(f"字幕下载失败（HTTP {r.status_code}）", "fetch")
        body = r.json().get("body")
        if not isinstance(body, list):
            raise BiliError("字幕内容格式异常", "fetch")
        lines = []
        for it in body:
            try:
                frm, to = float(it.get("from")), float(it.get("to"))
            except (TypeError, ValueError):
                continue
            content = (it.get("content") or "").strip()
            if content:
                lines.append({"from": frm, "to": to, "content": content})
        lines.sort(key=lambda x: x["from"])
        return lines

    def playurl(self, bvid: str, cid: int) -> dict:
        return self._get(
            "/x/player/wbi/playurl",
            {"bvid": bvid, "cid": cid, "qn": 0, "fnval": 16, "fnver": 0, "fourk": 1},
            signed=True,
        )

    def arc_search(self, mid: int, pn: int, ps: int = ARCHIVE_PAGE_SIZE) -> dict:
        return self._get("/x/space/wbi/arc/search",
                         {"mid": mid, "pn": pn, "ps": ps, "order": "pubdate"}, signed=True)

    def card(self, mid: int) -> dict:
        return self._get("/x/web-interface/card", {"mid": mid})


def pick_track(tracks: list) -> dict | None:
    """zh* 人工 > ai-zh > 第一条；空列表返回 None。"""
    if not tracks:
        return None
    for t in tracks:
        if (t.get("lan") or "").startswith("zh"):
            return t
    for t in tracks:
        if (t.get("lan") or "").startswith("ai-zh"):
            return t
    return tracks[0]


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def lines_to_transcript(lines: list) -> str:
    return "\n".join(f"[{fmt_ts(l['from'])}] {l['content']}" for l in lines)

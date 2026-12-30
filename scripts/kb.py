"""kb CLI —— 本地知识库的确定性采集工具（不调用任何模型）。

用法（统一由 kb/kb 包装脚本调用）：
  kb login [--timeout 300]          扫码登录 B 站，凭据存 kb/.secrets/bili.json
  kb whoami                         查看登录状态
  kb fetch <url|BV号> [--topic 技术|ai思考|项目] [--p N] [--audio] [--force]
                                    抓元信息+字幕 -> vault/<主题>/<条目>/；无字幕且 --audio 时准备音频
  kb arc <mid> [--limit N]          列出 UP 全部稿件（JSON）
  kb show <bvid>                    查看已入库条目的 meta
  kb set-transcript <bvid> <file> [--source asr]
                                    把转写文本写入 transcript.txt 并更新 meta
  kb wx <url> [--topic 技术|ai思考|项目] [--slug S] [--force]
                                    抓公众号文章 -> vault/<主题>/<日期>_<slug>/{note.md,meta.json}
  kb move <bvid|wx_id> <主题>        把条目移到指定主题目录并更新 meta.topic
  kb sync-plan                      对账 vault 与 ima ledger，输出待上传/更新/移动/孤儿列表
  kb sync-record <note.md> <media_id>
                                    add_knowledge 成功后回填 ledger（新条目或 REPLACE 覆盖）
  kb sync-remove <note.md|relpath>  从 ledger 移除一条（本地已删 / ima 已移 _trash 后）
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bili  # noqa: E402
from bili import BiliClient, BiliError, pick_track, lines_to_transcript  # noqa: E402

KB_ROOT = Path(__file__).resolve().parent.parent
VAULT = KB_ROOT / "vault"
TMP = KB_ROOT / "_tmp"
SECRETS = KB_ROOT / ".secrets" / "bili.json"
LEDGER = KB_ROOT / "_sync" / "ima_ledger.json"
TOPICS = ("ai思考", "技术", "项目")
INBOX = "_inbox"  # 未指定/判断不了主题时的落脚点，kb move 归档


def topic_dir(topic: str | None) -> Path:
    if not topic:
        return VAULT / INBOX
    if topic not in TOPICS:
        raise SystemExit(f"未知主题: {topic}（可选 {' / '.join(TOPICS)}）")
    return VAULT / topic

BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
P_RE = re.compile(r"[?&]p=(\d+)")
BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def _err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _safe_name(s: str, limit: int) -> str:
    s = BAD_CHARS.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:limit].strip(" .") or "untitled"


def _http_get_follow(url: str, timeout: int = 15):
    import requests
    return requests.get(url, headers={"User-Agent": bili.UA}, timeout=timeout, allow_redirects=True)


def parse_video_input(text: str, p_override: int | None) -> tuple[str, int]:
    text = text.strip()
    p = p_override
    # 手机分享常带文案（「【标题-哔哩哔哩】 https://b23.tv/xxx」）：先抠出 URL
    m_url = re.search(r"https?://[^\s，,。；;]+", text)
    url = m_url.group(0) if m_url else text
    if "b23.tv" in url or "bili2233.cn" in url:
        try:
            text = _http_get_follow(url).url
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"短链解析失败: {e}")
    elif url != text:
        text = url
    m = BV_RE.search(text)
    if not m:
        raise SystemExit("找不到 BV 号")
    if p is None:
        pm = P_RE.search(text)
        p = int(pm.group(1)) if pm else 1
    return m.group(1), max(1, p)


def find_video_dir(bvid: str) -> Path | None:
    if not VAULT.exists():
        return None
    for d in VAULT.glob("*/*"):
        if d.is_dir() and d.name.startswith(bvid):
            return d
    return None


def find_item_dir(item_id: str) -> Path | None:
    """按 meta.json 的 id 找条目目录（bilibili 的 bl_<bvid> / wechat 的 wx_<hash>）。"""
    for mp in VAULT.glob("*/*/meta.json"):
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if m.get("id") == item_id:
            return mp.parent
    return None


# ------------------------------------------------------------------ login
def cmd_login(args) -> int:
    import segno

    s = _login_session()
    TMP.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + args.timeout
    qr_idx = 0
    while time.time() < deadline:
        gen = s.get("https://passport.bilibili.com/x/passport-login/web/qrcode/generate", timeout=15).json()
        if gen.get("code") != 0:
            _err(f"生成二维码失败: {gen}")
            return 3
        key = gen["data"]["qrcode_key"]
        url = gen["data"]["url"]
        qr_idx += 1
        qr_path = TMP / f"bili_qr_{qr_idx}.png"
        segno.make(url, error="m").save(str(qr_path), scale=8, border=3)
        try:
            shutil.copy2(qr_path, TMP / "bili_qr.png")
        except Exception:
            pass
        _err(f"QR_IMAGE={qr_path}")
        _err("请用 B 站手机客户端扫码（二维码 180 秒有效）")

        scanned_notified = False
        while time.time() < deadline:
            time.sleep(2)
            try:
                j = s.get(
                    "https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
                    params={"qrcode_key": key}, timeout=15,
                ).json()
            except Exception as e:  # noqa: BLE001
                _err(f"轮询异常: {e}")
                continue
            data = j.get("data") or {}
            code = data.get("code")
            if code == 86101:
                continue
            if code == 86090:
                if not scanned_notified:
                    _err("已扫码，请在手机上点确认登录")
                    scanned_notified = True
                continue
            if code == 86038:
                _err("二维码过期，重新生成")
                break
            if code == 0 and j.get("code") == 0:
                return _finish_login(s, data)
            _err(f"未知登录状态: {j}")
            break
    _err("登录超时")
    return 4


def _login_session():
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": bili.UA, "Referer": "https://www.bilibili.com/"})
    return s


def _finish_login(s, data: dict) -> int:
    from urllib.parse import parse_qs, urlparse

    cookies = s.cookies.get_dict()
    refresh_token = None
    if data.get("url"):
        q = parse_qs(urlparse(data["url"]).query)
        refresh_token = (q.get("refresh_token") or [None])[0]
    if not cookies.get("SESSDATA"):
        _err("登录成功但未拿到 SESSDATA")
        return 5
    SECRETS.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "cookies": cookies,
        "refresh_token": refresh_token,
        "saved_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    SECRETS.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(SECRETS, 0o600)
    except Exception:
        pass
    c = BiliClient()
    nav = c.nav()
    _out({"status": "ok", "isLogin": nav.get("isLogin"), "mid": nav.get("mid"), "uname": nav.get("uname")})
    return 0 if nav.get("isLogin") else 5


def cmd_whoami(args) -> int:
    c = BiliClient()
    try:
        nav = c.nav()
    except BiliError as e:
        _out({"status": "error", "kind": e.kind, "message": str(e)})
        return 3
    _out({"status": "ok" if nav.get("isLogin") else "not_logged_in", "mid": nav.get("mid"), "uname": nav.get("uname")})
    return 0 if nav.get("isLogin") else 1


# ------------------------------------------------------------------ fetch
def cmd_fetch(args) -> int:
    bvid, p = parse_video_input(args.target, args.p)
    c = BiliClient()
    try:
        view = c.view(bvid)
        pages = view.get("pages") or []
        page = next((x for x in pages if x.get("page") == p), None) or (pages[0] if p == 1 else None)
        if not page:
            _out({"status": "error", "kind": "fetch", "message": f"找不到 P{p}"})
            return 3
        cid = page["cid"]
        multi = len(pages) > 1
        title = view["title"] + (f"（P{page['page']} {page.get('part') or ''}）".replace(" ）", "）") if multi else "")
        owner = view["owner"]
        mid = owner["mid"]
        tdir = topic_dir(args.topic)

        vdir = find_video_dir(bvid) if page["page"] == 1 else None
        if vdir is None:
            vdir = tdir / (f"{bvid}_{_safe_name(view['title'], 20)}" if page["page"] == 1
                           else f"{bvid}_p{page['page']}_{_safe_name(page.get('part') or view['title'], 16)}")
        elif args.topic and vdir.parent != tdir:
            # 已入库但改了主题：搬目录
            tdir.mkdir(parents=True, exist_ok=True)
            dst = tdir / vdir.name
            shutil.move(str(vdir), str(dst))
            vdir = dst
        vdir.mkdir(parents=True, exist_ok=True)

        meta_path = vdir / "meta.json"
        tr_path = vdir / "transcript.txt"
        old = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

        meta = {
            "id": f"bl_{bvid}" + (f"_p{page['page']}" if page["page"] > 1 else ""),
            "source": "bilibili",
            "topic": vdir.parent.name,
            "ima_title": f"[B站] {title}.md",
            "bvid": bvid,
            "aid": view.get("aid"),
            "cid": cid,
            "p": page["page"],
            "title": title,
            "url": f"https://www.bilibili.com/video/{bvid}/" + (f"?p={page['page']}" if page["page"] > 1 else ""),
            "author": owner["name"],
            "author_mid": mid,
            "published": dt.datetime.fromtimestamp(view["pubdate"]).strftime("%Y-%m-%d") if view.get("pubdate") else "",
            "duration": page.get("duration"),
            "desc": (view.get("desc") or "").strip(),
            "tname": view.get("tname") or "",
            "views": (view.get("stat") or {}).get("view"),
            "collected": dt.datetime.now().strftime("%Y-%m-%d"),
        }
        # 保留 agent 已写好的字段（tags / summary / note 相关）与旧状态判断
        for k in ("tags", "summary", "status", "transcript_source", "subtitle_lan", "asr_chars", "note"):
            if k in old:
                meta[k] = old[k]

        if old.get("status") == "ok" and tr_path.exists() and not args.force:
            meta["status"] = "ok"
            _write_meta(meta_path, meta)
            _out({"status": "cached", "bvid": bvid, "dir": str(vdir), "transcript": str(tr_path),
                  "transcript_source": old.get("transcript_source"), "title": title})
            return 0

        tracks, login_mid = c.subtitle_tracks(bvid, cid)
        track = pick_track(tracks)
        if track:
            lines = c.download_subtitle(track["subtitle_url"])
            if lines:
                tr_path.write_text(lines_to_transcript(lines) + "\n", encoding="utf-8")
                lan = track.get("lan") or ""
                src = "caption-ai" if lan.startswith("ai") else "caption-human"
                meta.update({"transcript_source": src, "subtitle_lan": lan, "status": "ok",
                             "lines": len(lines), "chars": sum(len(l["content"]) for l in lines)})
                _write_meta(meta_path, meta)
                _out({"status": "ok", "bvid": bvid, "title": title, "dir": str(vdir), "transcript": str(tr_path),
                      "transcript_source": src, "subtitle_lan": lan, "lines": len(lines), "duration": page.get("duration")})
                return 0
            # 空字幕按无字幕处理

        if not login_mid:
            meta["status"] = "need_login"
            _write_meta(meta_path, meta)
            _out({"status": "need_login", "bvid": bvid, "message": "未登录，字幕接口不会返回任何轨道；先 kb login"})
            return 4

        if not args.audio:
            meta["status"] = "no_subtitle"
            _write_meta(meta_path, meta)
            _out({"status": "no_subtitle", "bvid": bvid, "title": title, "dir": str(vdir),
                  "hint": "无字幕：直接重跑 --audio 走 ASR（无需询问用户），然后 AudioTranscribe + kb set-transcript"})
            return 0

        audio = _prepare_audio(c, bvid, cid, vdir, page["page"])
        meta.update({"status": "need_asr", "audio": audio["path"], "audio_seconds": audio.get("seconds")})
        _write_meta(meta_path, meta)
        _out({"status": "need_asr", "bvid": bvid, "title": title, "dir": str(vdir),
              "audio": audio["path"], "audio_mb": audio.get("mb"), "audio_seconds": audio.get("seconds"),
              "duration": page.get("duration"),
              "est_asr_points": audio.get("est_points"),
              "hint": "用内置 AudioTranscribe 转写该音频，然后 kb set-transcript 写入；est_asr_points 为按实测费率的估算"})
        return 0
    except BiliError as e:
        _out({"status": "error", "kind": e.kind, "message": str(e)})
        return 3


def _write_meta(path: Path, meta: dict) -> None:
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def _prepare_audio(c: BiliClient, bvid: str, cid: int, vdir: Path, page: int) -> dict:
    import requests

    data = c.playurl(bvid, cid)
    dash = data.get("dash") or {}
    audios = dash.get("audio") or []
    if not audios:
        raise BiliError("playurl 没有返回音轨（可能需要更高权限或该视频无音频）", "fetch")
    audios.sort(key=lambda a: a.get("bandwidth") or 0, reverse=True)
    a = audios[0]
    url = a.get("baseUrl") or a.get("base_url")
    suffix = "" if page == 1 else f"_p{page}"
    raw = vdir / f"audio_raw{suffix}.m4s"
    _err(f"下载音轨 {a.get('bandwidth')} bps ...")
    with requests.get(url, headers={"User-Agent": bili.UA, "Referer": "https://www.bilibili.com/"},
                      stream=True, timeout=60) as r:
        if r.status_code != 200:
            raise BiliError(f"音轨下载失败（HTTP {r.status_code}）", "fetch")
        with open(raw, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                if chunk:
                    f.write(chunk)
    out = vdir / f"audio{suffix}.mp3"
    ff = shutil.which("ffmpeg")
    if not ff:
        _err("找不到 ffmpeg，保留原始音轨文件")
        return {"path": str(raw), "mb": round(raw.stat().st_size / 1e6, 1)}
    cmd = [ff, "-y", "-loglevel", "error", "-i", str(raw), "-vn", "-ac", "1", "-ar", "16000",
           "-c:a", "libmp3lame", "-b:a", "48k", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out.exists():
        _err(f"ffmpeg 失败: {r.stderr[:300]}")
        return {"path": str(raw), "mb": round(raw.stat().st_size / 1e6, 1)}
    try:
        raw.unlink()
    except Exception:
        pass
    sec = _audio_seconds(out)
    # 按 2026-12-30 实测折算：195.81s 音频消耗 22.76 积分 -> 约 0.116 分/秒（≈7 分/分钟）
    return {"path": str(out), "mb": round(out.stat().st_size / 1e6, 1),
            "seconds": sec, "est_points": round(sec * 0.116, 1) if sec else None}


def _audio_seconds(path: Path) -> float | None:
    fp = shutil.which("ffprobe")
    if not fp:
        return None
    r = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 1)
    except Exception:
        return None


def cmd_arc(args) -> int:
    c = BiliClient()
    mid = int(args.mid)
    items: list[dict] = []
    pn = 1
    total = None
    try:
        while True:
            d = c.arc_search(mid, pn)
            vl = ((d.get("list") or {}).get("vlist")) or []
            total = (d.get("page") or {}).get("count") or 0
            for v in vl:
                items.append({
                    "bvid": v.get("bvid"), "title": v.get("title"),
                    "created": dt.datetime.fromtimestamp(v["created"]).strftime("%Y-%m-%d") if v.get("created") else "",
                    "length": v.get("length"), "play": v.get("play"),
                })
            if args.limit and len(items) >= args.limit:
                items = items[: args.limit]
                break
            if len(vl) < bili.ARCHIVE_PAGE_SIZE or len(items) >= total:
                break
            pn += 1
    except BiliError as e:
        _out({"status": "error", "kind": e.kind, "message": str(e), "got": len(items)})
        return 3
    try:
        card = c.card(mid).get("card") or {}
    except BiliError:
        card = {}
    _out({"status": "ok", "mid": mid, "uname": card.get("name") or "",
          "total": total, "count": len(items), "items": items})
    return 0


def cmd_show(args) -> int:
    bvid = args.bvid
    m = BV_RE.search(bvid)
    if m:
        bvid = m.group(1)
    d = find_video_dir(bvid)
    if not d or not (d / "meta.json").exists():
        _out({"status": "not_found", "bvid": bvid})
        return 1
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    meta["_dir"] = str(d)
    meta["_has_transcript"] = (d / "transcript.txt").exists()
    meta["_has_note"] = (d / "note.md").exists()
    _out(meta)
    return 0


ASR_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?),(\d+):(\d+(?:\.\d+)?),\d+\]\s*(.+)$")


def _normalize_transcript(text: str) -> str:
    """内置 AudioTranscribe 输出形如 [M:SS.mmm,M:SS.mmm,spk] 文本；
    统一成和字幕一致的 [mm:ss] 文本行，其余行原样保留。"""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = ASR_LINE.match(line)
        if m:
            start = int(m.group(1)) * 60 + float(m.group(2))
            body = m.group(5).strip()
            if body:
                out.append(f"[{bili.fmt_ts(start)}] {body}")
        else:
            out.append(line)
    return "\n".join(out)


def cmd_set_transcript(args) -> int:
    bvid = args.bvid
    m = BV_RE.search(bvid)
    if m:
        bvid = m.group(1)
    d = find_video_dir(bvid)
    if not d:
        _out({"status": "not_found", "bvid": bvid})
        return 1
    src = Path(args.file)
    if not src.exists():
        _out({"status": "error", "message": f"文件不存在: {src}"})
        return 1
    raw = src.read_text(encoding="utf-8", errors="replace").strip()
    text = _normalize_transcript(raw) if args.source == "asr" else raw
    if not text:
        _out({"status": "error", "message": "转写文本为空"})
        return 1
    (d / "transcript.txt").write_text(text + "\n", encoding="utf-8")
    meta_path = d / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta.update({"status": "ok", "transcript_source": args.source, "asr_chars": len(text)})
    meta.pop("audio", None)
    _write_meta(meta_path, meta)
    _out({"status": "ok", "bvid": bvid, "dir": str(d), "chars": len(text), "transcript_source": args.source})
    return 0


def cmd_move(args) -> int:
    item = args.item.strip()
    m = BV_RE.search(item)
    d = find_video_dir(m.group(1)) if m else (find_item_dir(item) or find_item_dir(f"wx_{item}"))
    if not d:
        _out({"status": "not_found", "item": item})
        return 1
    tdir = topic_dir(args.topic)
    if d.parent == tdir:
        _out({"status": "noop", "dir": str(d), "topic": args.topic})
        return 0
    tdir.mkdir(parents=True, exist_ok=True)
    dst = tdir / d.name
    if dst.exists():
        _out({"status": "error", "message": f"目标已存在: {dst}"})
        return 1
    shutil.move(str(d), str(dst))
    mp = dst / "meta.json"
    if mp.exists():
        meta = json.loads(mp.read_text(encoding="utf-8"))
        meta["topic"] = args.topic
        _write_meta(mp, meta)
    _out({"status": "moved", "from": str(d), "to": str(dst), "topic": args.topic})
    return 0


def cmd_wx(args) -> int:
    import wechat
    res = wechat.build(args.url, slug=args.slug, force=args.force, topic=args.topic)
    _out(res)
    return 0 if res.get("status") in ("ok", "cached") else 1


# ------------------------------------------------------------------ ima sync
def _load_ledger() -> dict:
    if LEDGER.exists():
        try:
            return json.loads(LEDGER.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {"version": 2, "kb_id": "", "kb_name": "", "folders": {}, "items": {}}


def _save_ledger(ledger: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
    LEDGER.write_bytes(data.encode("utf-8"))


def _sha256_file(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _note_frontmatter(path: Path) -> dict:
    """极简 frontmatter 读取（只取顶层 `key: value` 单行，够 status 判断用）。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    fm = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return fm


def _note_rel(note_path: Path) -> str:
    note_path = note_path.resolve()
    try:
        return note_path.relative_to(KB_ROOT.resolve()).as_posix()
    except ValueError:
        raise SystemExit(f"note 不在 kb 目录内: {note_path}")


def _resolve_note(arg: str) -> Path:
    """接受：绝对路径 / 相对 KB_ROOT / 相对 vault / 只给条目目录名。"""
    p = Path(arg)
    cands = [p] if p.is_absolute() else [KB_ROOT / p, VAULT / p, KB_ROOT / "_sync" / p]
    for c in cands:
        if c.is_file() and c.name == "note.md":
            return c
    for c in cands:
        d = c if c.is_dir() else None
        if d and (d / "note.md").is_file():
            return d / "note.md"
    raise SystemExit(f"找不到 note.md: {arg}")


def cmd_sync_plan(args) -> int:
    ledger = _load_ledger()
    items: dict = ledger.get("items") or {}
    folders: dict = ledger.get("folders") or {}
    plan, orphans, skipped = [], [], []
    seen = set()

    for note in sorted(VAULT.glob("*/*/note.md")):
        rel = _note_rel(note)
        seen.add(rel)
        meta_p = note.parent / "meta.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
        fm = _note_frontmatter(note)
        status = fm.get("status") or meta.get("status") or ""
        if status != "done":
            skipped.append({"path": rel, "reason": f"status={status or 'unknown'}"})
            continue
        topic = meta.get("topic") or note.parent.parent.name
        folder_id = folders.get(topic)
        ima_title = meta.get("ima_title") or (fm.get("title") or note.parent.name) + ".md"
        sha = _sha256_file(note)
        size = note.stat().st_size
        item = items.get(rel)
        base = {"path": rel, "topic": topic, "folder_id": folder_id, "ima_title": ima_title,
                "sha256": sha, "bytes": size}
        if not folder_id:
            base.update({"action": "no_folder", "reason": f"ledger.folders 里没有主题 {topic}"})
            plan.append(base)
        elif item is None or item.get("status") == "orphan":
            base.update({"action": "upload", "reason": "新条目" if item is None else "此前标记 orphan"})
            plan.append(base)
        elif item.get("sha256") != sha:
            base.update({"action": "update", "reason": "内容已变，同名 REPLACE 重传",
                         "old_media_id": item.get("media_id"), "old_version": item.get("version")})
            plan.append(base)
        elif item.get("folder_id") != folder_id:
            base.update({"action": "move", "reason": f"主题变更 {item.get('folder')} -> {topic}",
                         "media_id": item.get("media_id"), "src_folder": item.get("folder"),
                         "src_folder_id": item.get("folder_id")})
            plan.append(base)

    for rel, item in items.items():
        if rel not in seen and item.get("status") != "orphan":
            orphans.append({"path": rel, "media_id": item.get("media_id"),
                            "folder": item.get("folder"), "folder_id": item.get("folder_id"),
                            "ima_title": item.get("ima_title"), "sha256": item.get("sha256"),
                            "note": "本地 note 已不存在；确认不要了就把该 media 移到 _trash 后 kb sync-remove"})
    for rel, item in items.items():
        if item.get("status") == "orphan" and rel not in seen:
            orphans.append({"path": rel, "media_id": item.get("media_id"), "folder": item.get("folder"),
                            "folder_id": item.get("folder_id"), "ima_title": item.get("ima_title"),
                            "sha256": item.get("sha256"), "note": "已标 orphan，待人工处理"})

    # 本地改名/换主题（kb move）→ 旧路径成孤儿、新路径像新条目：按 sha256 对上后归为 rekey / move
    matched_orphans = set()
    for p in plan:
        if p["action"] != "upload":
            continue
        for o in orphans:
            if o["path"] in matched_orphans or o.get("sha256") != p["sha256"]:
                continue
            matched_orphans.add(o["path"])
            p["old_path"] = o["path"]
            p["media_id"] = o["media_id"]
            p["src_folder"] = o["folder"]
            p["src_folder_id"] = o["folder_id"]
            if o["folder_id"] == p["folder_id"]:
                p["action"] = "rekey"
                p["reason"] = "路径变了但同文件夹：只调 kb sync-record 重登记，不用动 ima"
            else:
                p["action"] = "move"
                p["reason"] = f"主题变更 {o['folder']} -> {p['topic']}：move_knowledge 到目标文件夹"
            break
    orphan_list = [o for o in orphans if o["path"] not in matched_orphans]
    for o in orphan_list:
        o.pop("sha256", None)

    counts: dict = {}
    for p in plan:
        counts[p["action"]] = counts.get(p["action"], 0) + 1
    _out({"kb_id": ledger.get("kb_id"), "kb_name": ledger.get("kb_name"), "folders": folders,
          "counts": {**counts, "orphan": len(orphan_list), "skipped": len(skipped)},
          "plan": plan, "orphans": orphan_list, "skipped": skipped})
    return 0


def cmd_sync_record(args) -> int:
    note = _resolve_note(args.note)
    rel = _note_rel(note)
    meta_p = note.parent / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    ledger = _load_ledger()
    folders: dict = ledger.get("folders") or {}
    topic = meta.get("topic") or note.parent.parent.name
    folder_id = folders.get(topic)
    if not folder_id:
        _out({"status": "error", "message": f"ledger.folders 里没有主题 {topic}；先补 folders 映射"})
        return 1
    fm = _note_frontmatter(note)
    ima_title = meta.get("ima_title") or (fm.get("title") or note.parent.name) + ".md"
    sha = _sha256_file(note)
    size = note.stat().st_size
    items = ledger.setdefault("items", {})
    # 同一个 media_id 只允许出现在一个路径下：本地 kb move 改目录后按新路径重登记，旧路径自动清掉
    same_media = [(r, it) for r, it in items.items() if r != rel and it.get("media_id") == args.media_id]
    for r, _ in same_media:
        items.pop(r, None)
    prev = items.get(rel) or (same_media[0][1] if same_media else {})
    version = prev.get("version", 1) if (prev and prev.get("sha256") == sha) else (prev.get("version", 0) + 1)
    entry = {
        "kb_id": ledger.get("kb_id", ""),
        "folder": topic,
        "folder_id": folder_id,
        "media_id": args.media_id,
        "ima_title": ima_title,
        "sha256": sha,
        "bytes": size,
        "version": version,
        "status": "active",
        "synced_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    items[rel] = entry
    _save_ledger(ledger)
    _out({"status": "ok", "path": rel, "entry": entry})
    return 0


def cmd_sync_remove(args) -> int:
    arg = args.note.strip()
    try:
        rel = _note_rel(Path(arg)) if Path(arg).is_absolute() else arg.replace("\\", "/")
        if not Path(arg).is_absolute() and (KB_ROOT / arg).is_file():
            rel = _note_rel(KB_ROOT / arg)
    except SystemExit:
        rel = arg.replace("\\", "/")
    ledger = _load_ledger()
    items = ledger.get("items") or {}
    removed = items.pop(rel, None)
    if removed is None:
        _out({"status": "not_found", "path": rel})
        return 1
    _save_ledger(ledger)
    _out({"status": "removed", "path": rel, "media_id": removed.get("media_id"),
          "ima_title": removed.get("ima_title")})
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("login")
    p.add_argument("--timeout", type=int, default=300)
    p.set_defaults(fn=cmd_login)

    p = sub.add_parser("whoami")
    p.set_defaults(fn=cmd_whoami)

    p = sub.add_parser("fetch")
    p.add_argument("target")
    p.add_argument("--p", type=int, default=None)
    p.add_argument("--audio", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--topic", default=None, choices=list(TOPICS), help="主题目录；不传落 _inbox")
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("arc")
    p.add_argument("mid")
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(fn=cmd_arc)

    p = sub.add_parser("show")
    p.add_argument("bvid")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("set-transcript")
    p.add_argument("bvid")
    p.add_argument("file")
    p.add_argument("--source", default="asr", choices=["asr", "manual"])
    p.set_defaults(fn=cmd_set_transcript)

    p = sub.add_parser("wx")
    p.add_argument("url")
    p.add_argument("--slug", default=None)
    p.add_argument("--force", action="store_true")
    p.add_argument("--topic", default=None, choices=list(TOPICS), help="主题目录；不传落 _inbox")
    p.set_defaults(fn=cmd_wx)

    p = sub.add_parser("move")
    p.add_argument("item")
    p.add_argument("topic", choices=list(TOPICS))
    p.set_defaults(fn=cmd_move)

    p = sub.add_parser("sync-plan")
    p.set_defaults(fn=cmd_sync_plan)

    p = sub.add_parser("sync-record")
    p.add_argument("note")
    p.add_argument("media_id")
    p.set_defaults(fn=cmd_sync_record)

    p = sub.add_parser("sync-remove")
    p.add_argument("note")
    p.set_defaults(fn=cmd_sync_remove)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

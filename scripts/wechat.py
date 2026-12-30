"""微信公众号文章抓取（确定性，不调模型）：URL 规范化 -> 取 HTML -> 转 Markdown。

已知限制：正文里的数学公式在微信页面中是内联 MathJax SVG（只有 path，没有文本），
转 Markdown 时会丢失，统一用 `[式]` 占位；images 保留 mmbiz 原始 URL。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html as html_mod
import re
from urllib.parse import parse_qs, urlparse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
FAIL_PAT = [
    ("deleted", ("该内容已被发布者删除", "此内容因违规无法查看", "该公众号已迁移", "内容已被删除")),
    ("blocked", ("环境异常", "完成验证后即可继续访问", "请在微信客户端打开链接")),
]


def normalize_url(url: str) -> str:
    """保留 /s/<code> 或 __biz/mid/idx/sn 四参，去掉追踪参数与锚点。"""
    url = html_mod.unescape(url.strip())
    u = urlparse(url)
    if "/s/" in u.path:
        code = u.path.split("/s/", 1)[1].strip("/")
        return f"https://mp.weixin.qq.com/s/{code}"
    qs = parse_qs(u.query)
    keep = []
    for k in ("__biz", "mid", "idx", "sn"):
        if k in qs:
            keep.append(f"{k}={qs[k][0]}")
    if keep:
        return "https://mp.weixin.qq.com/s?" + "&".join(keep)
    return url.split("#")[0]


def extract_url(text: str) -> str:
    m = re.search(r"https?://[^\s，,。；;）)]+", text)
    return m.group(0) if m else text.strip()


def fetch_html(url: str, timeout: int = 30) -> tuple[str, str]:
    import requests
    r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
    r.encoding = r.apparent_encoding or "utf-8"
    return r.text, r.url


def check_fail(page: str) -> str | None:
    for kind, pats in FAIL_PAT:
        for p in pats:
            if p in page:
                return kind
    return None


def _first(pat: str, page: str) -> str:
    m = re.search(pat, page)
    if not m:
        return ""
    return html_mod.unescape(m.group(1)).strip()


def parse_meta(page: str) -> dict:
    title = _first(r'<meta property="og:title" content="([^"]*)"', page) \
        or _first(r"var msg_title = '([^']*)'", page)
    nick = _first(r'var nickname = htmlDecode\("([^"]*)"\)', page)
    author = _first(r'var author = "([^"]*)"', page)
    desc = _first(r'<meta property="og:description" content="([^"]*)"', page)
    ct = _first(r'var ct = "(\d+)"', page)
    published = dt.datetime.fromtimestamp(int(ct)).strftime("%Y-%m-%d") if ct else ""
    return {"title": title, "nickname": nick or "未知公众号", "article_author": author,
            "digest": desc, "published": published}


def body_to_md(page: str) -> tuple[str, int, int]:
    """返回 (markdown, 公式占位数量, 图片数量)。"""
    from bs4 import BeautifulSoup
    from markdownify import markdownify as md

    soup = BeautifulSoup(page, "html.parser")
    content = soup.find(id="js_content")
    if content is None:
        raise ValueError("页面里找不到 js_content（可能不是图文，或页面被风控）")
    for t in content.find_all(["script", "style", "iframe", "noscript"]):
        t.decompose()
    n_math = 0
    for sv in content.find_all("svg"):
        sv.replace_with("[式]")
        n_math += 1
    n_img = 0
    for img in content.find_all("img"):
        src = img.get("data-src") or img.get("src") or ""
        alt = (img.get("alt") or "").replace("|", " ").replace("\n", " ").strip()
        holder = soup.new_tag("p")
        holder.string = f"IMGPH|{alt}|{src}"
        img.replace_with(holder)
        n_img += 1
    out = md(str(content), heading_style="ATX", bullets="-", strip=["span"],
             escape_underscores=False, escape_asterisks=False)
    out = out.replace("\xa0", " ")
    out = re.sub(r"\n{3,}", "\n\n", out)
    lines = [l.rstrip() for l in out.splitlines()]
    lines = [re.sub(r"^IMGPH\|(.*?)\|(.*)$",
                    lambda m: f"![{m.group(1).strip()}]({m.group(2).strip()})", l)
             for l in lines]
    # 「Part 0X」「标题」两行合成二级标题（腾讯技术工程这类长文的分部页）
    res, i = [], 0
    while i < len(lines):
        l = lines[i]
        if re.fullmatch(r"Part 0\d", l.strip()) and i + 2 < len(lines):
            res.append(f"## Part {l.strip()[-2:]} · {lines[i + 2].strip()}")
            i += 3
            continue
        res.append(l)
        i += 1
    return "\n".join(res).strip() + "\n", n_math, n_img


def _yaml_str(s: str) -> str:
    if s == "" or re.search(r'[:#\[\]{}&*!|>\'"%@`,]', s) or s != s.strip():
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return s


def _slug(title: str, override: str | None) -> str:
    s = override or title
    s = BAD_CHARS.sub(" ", s)
    s = s.replace("：", " ").replace(":", " ").replace("——", " ").replace("—", " ")
    s = re.sub(r"\s+", "-", s).strip("-._ ")
    return (s[:28].strip("-._") or "untitled")


def build(article_url: str, slug: str | None = None, force: bool = False,
          topic: str | None = None) -> dict:
    from pathlib import Path

    kb_root = Path(__file__).resolve().parent.parent
    vault = kb_root / "vault"
    tdir = vault / (topic or "_inbox")

    url = normalize_url(extract_url(article_url))
    wid = "wx_" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]

    # 去重：扫 vault/<主题>/<条目>/meta.json 的 id / url
    if vault.exists():
        for mp in vault.glob("*/*/meta.json"):
            try:
                import json
                m = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if m.get("id") == wid or m.get("url") == url:
                if not force:
                    d = mp.parent
                    return {"status": "cached", "id": wid, "dir": str(d), "title": m.get("title"),
                            "note": str(d / "note.md") if (d / "note.md").exists() else None}

    page, final_url = fetch_html(url)
    bad = check_fail(page)
    if bad:
        return {"status": "failed", "reason": bad, "url": url, "chars": len(page)}

    meta = parse_meta(page)
    if not meta["title"]:
        return {"status": "failed", "reason": "no_title", "url": url}
    body, n_math, n_img = body_to_md(page)

    import json
    today = dt.date.today().isoformat()
    pub = meta["published"] or today
    folder = f"{pub}_{_slug(meta['title'], slug)}"
    d = tdir / folder
    d.mkdir(parents=True, exist_ok=True)

    fm_lines = [
        "---",
        f"id: {wid}",
        f"title: {_yaml_str(meta['title'])}",
        "source: wechat",
        f"topic: {tdir.name}",
        f"url: {url}",
        f"author: {_yaml_str(meta['nickname'])}",
    ]
    if meta["article_author"]:
        fm_lines.append(f"article_author: {_yaml_str(meta['article_author'])}")
    fm_lines += [
        f"published: {pub}",
        f"collected: {today}",
        f"words: {len(re.sub(r'\\s', '', body))}",
        f"images: {n_img}",
        f"math_stripped: {n_math}",
        "tags: []",
        'summary: ""',
        "status: draft",
        "---",
    ]
    note = "\n".join(fm_lines) + "\n\n## 原文\n\n" + body
    (d / "note.md").write_bytes(note.encode("utf-8"))
    (d / "meta.json").write_bytes(json.dumps({
        "id": wid, "source": "wechat", "topic": tdir.name,
        "ima_title": f"[公众号] {meta['title']}.md", "url": url, "title": meta["title"],
        "author": meta["nickname"], "article_author": meta["article_author"],
        "published": pub, "collected": today, "digest": meta["digest"],
        "words": len(re.sub(r"\s", "", body)), "images": n_img, "math_stripped": n_math,
        "status": "draft", "final_url": final_url,
    }, ensure_ascii=False, indent=1).encode("utf-8"))
    return {"status": "ok", "id": wid, "dir": str(d), "note": str(d / "note.md"),
            "topic": tdir.name,
            "title": meta["title"], "author": meta["nickname"],
            "article_author": meta["article_author"], "published": pub,
            "words": len(re.sub(r"\s", "", body)), "images": n_img, "math_stripped": n_math,
            "headings": sum(1 for l in body.splitlines() if l.startswith("#"))}

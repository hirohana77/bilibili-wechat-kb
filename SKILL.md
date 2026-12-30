---
name: bilibili-wechat-kb
slug: bilibili-wechat-kb
displayName: B站与公众号文章知识库
display_name: B站与公众号文章知识库
display_name_en: Bilibili & WeChat Article Knowledge Base
description: "个人知识库收件技能（知识管理）：把 B 站视频（bilibili）与微信公众号文章（mp.weixin.qq.com）收进本地 Markdown 知识库 vault，按主题（ai思考/技术/项目）归档；B 站有字幕用字幕、无字幕自动下载音频转写（ASR），生成结构化笔记 note.md（要点、章节、追问线索、纠错记录），并可单向镜像同步到 ima 知识库。当用户发来 B 站视频链接 / BV 号 / b23.tv 短链 / 手机分享文案 / 公众号文章链接，或者说「收进知识库 / 入库 / 存到 kb / 整理成笔记 / 收藏这篇文章 / 同步 ima / 把这个 UP 的视频批量收了 / 这条归到技术 / 把这条删掉 / 之前存过的 X 在哪」时使用。"
description_zh: "把 B 站视频与微信公众号文章收进本地 Markdown 知识库：自动抓字幕或音频转写，写成结构化笔记，并按主题归档，可选镜像同步到 ima。"
description_en: "Collect Bilibili videos and WeChat Official Account articles into a local Markdown knowledge base. Fetches subtitles or transcribes audio, writes structured notes, and optionally mirrors them to ima."
version: 1.0.0
author: hirohana77
tags: [知识库, B站, 公众号, Markdown, 笔记]
license: MIT
category: 知识管理
examples_zh:
  - "把这条 B 站视频收进知识库：https://www.bilibili.com/video/BV1xx411c7mD"
  - "这篇公众号文章入库：https://mp.weixin.qq.com/s/xxxxxxxx"
  - "把这个 UP 的视频批量收了，放到技术主题"
examples_en:
  - "Save this Bilibili video to my knowledge base: https://www.bilibili.com/video/BV1xx411c7mD"
  - "Add this WeChat article to my knowledge base: https://mp.weixin.qq.com/s/xxxxxxxx"
agent_created: true
---

# 个人知识库 kb

本地 `vault/` 是**权威副本**，ima 知识库只是**镜像**（单向 本地 → ima，可不用）。
`scripts/kb` CLI 负责确定性动作（抓取、转写落盘、对账、搬迁）；**笔记内容由子代理读原文后撰写**。全程不接任何外部 LLM API，凭据不读不打印。

**执行方式：内容处理一律交给子代理。** 主 agent 只做路由、预检、派发、ima 同步、发结果卡；**不读** transcript / 文章正文 / note.md，只收子代理回的一小段 JSON。几万字的上下文关在子代理里，收完即销毁，下一条资料进来不会继承上一条的上下文。子代理提示词模板在 `references/subagent.md`。

## 0. 路径与前置

```bash
KB="<本技能目录绝对路径>"          # 即本文件 SKILL.md 所在目录
bash "$KB/scripts/kb" whoami     # ok / not_logged_in；B 站抓取需要登录
bash "$KB/scripts/kb" sync-plan  # 可选：看 ima 账本差量
```

- `$KB` = 本 skill 目录：`scripts/` 是 CLI 工具，`vault/`（笔记）、`_sync/`（ima 账本）、`_tmp/`（临时文件）、`.secrets/`（凭据）都在这里，技能自包含、整个目录可搬走。
- 不确定绝对路径时，从本文件（SKILL.md）所在目录推；目录不存在就报错问用户，不要自己另建一套。
- 若 `scripts/kb` 提示缺 Python 依赖：`python -m pip install -r "$KB/scripts/requirements.txt"`；无字幕抽音轨还需要系统里有 `ffmpeg`。
- 凭据 `$KB/.secrets/bili.json`：不读内容、不打印、不进笔记、不进 ima。
- 本 skill 的参考资料在 `$KB/references/`：`video-note.md`、`wechat-note.md`、`ima-sync.md`、`subagent.md`（子代理模板）。主 agent 派发子代理时整段复制模板；笔记模板由子代理读。
- 临时文件放 `$KB/_tmp/`；代码在 `$KB/scripts/`，**不要改代码来绕问题**，报错按本文规则处理。

## 1. 路由

| 用户给的 / 要的 | 走 |
|---|---|
| B 站视频链接 / BV 号 / b23.tv 短链 / 带文案的手机分享串 | §2 收视频 |
| `mp.weixin.qq.com/s/...` 链接或分享文本 | §3 收公众号 |
| 「把这个 UP 的都收了」/ space 链接 / 一串 BV | §5 批量 |
| 「这条归到技术 / 放错主题了」 | `bash "$KB/scripts/kb" move <bvid\|wx_id> <主题>`，再按 §4 同步 |
| 「同步到 ima」/「传 ima」 | §4 |
| 「删掉这条 / 这是测试条目」 | §6 |
| 「之前存过的 X 在哪 / 说了什么」 | ima `search_knowledge_chunk_pro`（`kb_id` 见 `_sync/ima_ledger.json`）；或本地 `grep -rl` 搜 vault |

主题只有三个：`技术`（原理/工程/工具用法）、`ai思考`（AI 观点、判断、方法论、行业观察）、`项目`（用户自己项目的参考/复盘/设计）。拿不准落 `_inbox`，读完内容再 `kb move` 归档。**来源不进目录**，只体现在 ima 文件名前缀 `[B站] ` / `[公众号] `（`meta.ima_title`，脚本已写）。

## 2. 收一篇 B 站视频（主 agent 只调度）

1. **预检登录**：`bash "$KB/scripts/kb" whoami`。返回 `not_logged_in` → 先登录：后台运行 `bash "$KB/scripts/kb" login --timeout 300`，它每 180s 刷新并把二维码写到 `$KB/_tmp/bili_qr.png`（stderr 打 `QR_IMAGE=<路径>`）；用 `present_files` 把这张 png 给用户，请用户用 B 站手机 App 扫码并在手机上确认；等后台任务退出，输出 `{"status":"ok",...}` 即成功。不要把登录输出里的 cookie 贴出来。`whoami` 已经 `ok` 就跳过。
2. **派发子代理**（`general-purpose`）：把 `references/subagent.md`「视频单条模板」整段复制，替换 `$KB` 绝对路径、用户原始输入（整段手机分享文案原样给，脚本会抠链接）、主题（用户说了才指定；没说就交给子代理读完判断并 `kb move`，拿不准留 `_inbox`）。抓取 → 无字幕自动转写 → 写 note → 归档全在子代理里完成。
3. **读回报 JSON**（`status` = `done` / `partial` / `failed`）：
   - `failed` 且 `error` 以 `risk` 开头：等 5 分钟再派一次（最多 1 次）。
   - `failed` 且 `error` = `need_login`：回第 1 步登录后再派一次。
   - `failed` 且 `error` 以 `asr_auth` 开头：转写被权限确认拦下。告诉用户在弹窗里点「本次会话始终允许」（或确认），用户确认后再派一次；不重复硬试。
   - 其他 `failed`：如实告诉用户 `error`，不反复重试。
   - `partial`：纯音乐/无人声，正常跳过，回复里说明原因。
4. **同步 ima**（§4，主 agent 独占，子代理不做）。
5. 用回报字段发**结果卡**（§8）。不读 `note.md` / `transcript.txt`。

一条消息里贴了多条视频链接：每个链接派一个子代理，并发 ≤ 3；全部回报后统一跑一次 §4，再逐条发卡或合并发一张。

## 3. 收一篇公众号文章（主 agent 只调度）

1. **派发子代理**（`general-purpose`）：复制 `references/subagent.md`「公众号单条模板」，替换 `$KB`、用户原始串（链接或分享文本）、主题/短名（用户给了才带）。子代理自己 `kb wx` → 改写 note → 归档。
2. **读回报 JSON**：
   - `failed` 且 `error` 以 `wx_failed` 开头（`deleted` / `blocked` / `no_title`）：告诉用户抓不到（已删除/违规/被验证拦截），**不重试、不换 UA 硬刷**。
   - 其他 `failed`：如实转告 `error`。
   - `done`：继续。
3. **同步 ima**（§4，主 agent 独占）。
4. 用回报字段发**结果卡**（§8）。`math_stripped > 0` 或 `images > 0` 时按 §7 说明公式占位/图片外链。不读 note 全文。

## 4. 同步 ima（单向 本地 → ima）

默认每条 note 写完（`status: done`）就同步；用户明确说「先不同步」才跳过。**同步只由主 agent 做**（单条、多条、批量都一样）：子代理不碰 ima，账本只有一个写者；一批子代理全部回报后再统一跑本节。没配 ima（`sync-plan` 报缺 `kb_id` / `folders`）时跳过本节，并在回复里说明「未配置 ima」。

1. 对账：`bash "$KB/scripts/kb" sync-plan` → JSON `{kb_id, kb_name, folders, counts, plan[], orphans[], skipped[]}`。只处理 `plan`：
   - `upload`（新条目）/ `update`（内容变了，同名 REPLACE 重传）：走下面 2 的三步上传。
   - `move`（`kb move` 换了主题，旧路径成孤儿、按 sha256 对上）：`mcp__ima-mcp__move_knowledge` 把 `media_id` 移到 `folder_id`（src/dst 都是 `kb_id`），再 `bash "$KB/scripts/kb" sync-record <新 note.md 路径> <media_id>`（自动删旧路径记录、保留 version）。
   - `rekey`（只是目录改名、文件夹没变）：直接 `bash "$KB/scripts/kb" sync-record <note.md> <media_id>`，不动 ima。
   - `no_folder`：`ledger.folders` 缺主题映射 → 报给用户，别乱传。
   - `orphans`：本地已没有的 ledger 条目 → 只汇报；用户确认不要了才按 §6 处理。
   - `skipped`：`status` 不是 done 的（draft/partial）不传。
2. **三步上传**（详细参数、curl 模板、字段说明见 `references/ima-sync.md`）：
   - 加载工具：`ToolSearch` tool_names `["mcp__ima-mcp__create_media","mcp__ima-mcp__add_knowledge"]`（要 `move_knowledge`/检索验证再加）。若 ima 工具不可用/连接断开，用 `workbuddy_request_mcp_connection` 请求 `ima-mcp`，不要伪造结果。
   - `create_media`：`{knowledge_base_id, file_name: ima_title, file_size: note.md 实际字节数, content_type: "text/markdown", file_ext: "md", apply_upload_mode: 1}`。记下返回的 `media_id`、`upload_url.presigned_url`、`upload_url.auth_headers`。
   - 立刻用 curl PUT 上传（URL 约 12 小时过期，但别拖延）：`-H` 原样带 `auth_headers` 里的每个头（`Content-Type` / `Content-Length` / `x-cos-acl`），`--data-binary @note.md`，`-w "HTTP=%{http_code} uploaded=%{size_upload}\n"`。**必须 HTTP=200 且 uploaded == file_size**；不一致就从头重来（重新 `create_media`）。
   - `add_knowledge`：`{knowledge_base_id, media_id, folder_id, duplicate_name_strategy: "DUPLICATE_NAME_STRATEGY_REPLACE"}`。同文件夹同名覆盖、不产生重复；新 media_id 就是本次 `create_media` 返回的那个。
   - 成功后立刻回填：`bash "$KB/scripts/kb" sync-record "<note.md 路径>" <media_id>`。
3. 汇报：哪些上传/更新/移动成功、哪些跳过、有没有孤儿。别把预签名 URL 留在最终回复里。

## 5. 批量（子代理切片，不接外部 API）

1. `bash "$KB/scripts/kb" arc <mid> [--limit N]` 拿稿件清单（或用户给的一串链接/BV）。先问清主题、范围、是否同步 ima（用户已说的按用户说的做）。**若清单为空/报错，如实转告**。
2. 主 agent 只做切片和派发：每片 3–5 条，**并发 ≤ 3 个** `general-purpose` 子代理，提示词用 `references/subagent.md`「批量切片模板」。详细的抓取/转写/写 note 规则都在该模板里，不要另写一份。
3. 子代理逐条跑完视频流程并 `kb move` 归档，最后回 JSON 数组（每条 `{id, title, status, topic, one_liner, error}`）。
4. 主 agent 只汇总：`failed` 的按 §2 规则处理（`risk` 等 5 分钟、`need_login` 登录后重派，最多 1 次；可交新子代理只跑失败条目）；仍落 `_inbox` 的按回报的 `topic` 跑 `kb move`；然后统一跑 §4 同步。
5. 全量完成后可写 `_profile.md`（UP 画像：topics/series/viewpoints/style/audience/evolution，带证据 bvid）；用户没要就先不做。

## 6. 删除条目（含测试条目）

ima 没有删除接口，只能移到 `_trash` 文件夹。用户明确说删之后：

1. 找条目：本地目录 `vault/<主题>/<条目>/`；账本 `sync-plan` 或 `_sync/ima_ledger.json` 里拿 `media_id`、`folder_id`。
2. ima 有记录：`mcp__ima-mcp__move_knowledge` `{src_knowledge_base_id: kb_id, dst_knowledge_base_id: kb_id, dst_folder_id: <folders._trash>, infos:[{media_id}]}`，确认 `ret_code=0`。
3. 删本地条目目录（只删这一个目录，别删主题目录）；`bash "$KB/scripts/kb" sync-remove "<vault/.../note.md 相对路径>"`（目录删了也能按路径删）。
4. 告诉用户：ima 侧只是移入回收站（`_trash`），需要的话在 ima 客户端里手动彻底删除。

## 7. 硬规则与坑

- **无字幕直接走 ASR，不问用户**；只有纯音乐/无人声才 `partial` 跳过。
- 字幕优先级脚本已定：人工 `zh*` > `ai-zh` > 第一条；`transcript_source` 如实标 `caption-human` / `caption-ai` / `asr`，不冒充。
- 章节时间戳必须是 transcript 里真实出现过的时间点；首章 `00:00`；2–12 章、约 180s 一章；不编造没讲的内容。
- ASR 纠错只改三类：同音错字、专有名词、口癖重复；不改写不润色；逐条记进 `## 纠错记录`；`transcript.txt` 保持原样。
- 标题保留原样，不做标题党改写。`summary`：视频 120–250 字，公众号 ≤60 字。
- 所有写文件用 UTF-8 + LF（`write_bytes`），尤其是 `note.md`——CRLF 会让字节数与 `create_media(file_size)` 不符，上传被截断。
- B 站风控：请求全局串行（CLI 内置 ≥700ms 间隔）；`-352/-412/-509/-799` 或 HTTP 412 属于 `risk`，等 5 分钟；批量并发 ≤3、单稿最多重试 2 次。
- **内容处理只走子代理**：主 agent 不读 transcript / note 正文 / 文章原文；子代理不做 ima 同步，也不碰账本；并发 ≤ 3，`risk` 等 5 分钟。
- 凭据 `.secrets/bili.json` 不进 vault、不进 note、不进 ima、不出现在回复里。
- ima 的 `REPLACE` 不产生重复，但 `media_id` 会换新——ledger 永远用最新 `create_media` 的 media_id。
- 公众号公式是 `[式]` 占位，别试图还原；图片是 mmbiz 外链，别下载。
- 大 note（>50 KB）在 ima 里解析要 20–30s，期间搜不到是正常的，别当成失败重传。

## 8. 结果卡格式（回复用户时）

```
已收录《标题》｜UP 或 公众号名｜时长或字数｜字幕：人工 zh-Hans / AI 字幕 / ASR 转写（纠错 N 处）
主题：技术 ｜ 章节 N ｜ ima：已同步 ✓
一句话结论：……（取自回报的 one_liner）
（ASR 附 corrections；公众号附公式/图片损失说明；partial 说明跳过原因）
```

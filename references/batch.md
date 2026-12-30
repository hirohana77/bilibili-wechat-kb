# 批量收 UP 主视频（子代理模板）

原因：B 站风控按账号限速，主 agent 串行太慢；子代理各自调 `kb` CLI 并行，**并发 ≤ 3**，每片 3–5 条。子代理不做 ima 同步（统一由主 agent 做）。

## 主 agent 步骤

1. 拿清单：`bash "$KB/scripts/kb" arc <mid> [--limit N]`（或用户给的一串 BV / 链接）。确定主题（`技术`/`ai思考`/`项目`，拿不准让子代理回「主题建议」，主 agent 最后 `kb move`）和范围（条数 / 年份）。
2. 切片并起子代理：每片 3–5 个 bvid，**同时最多 3 个** `general-purpose` 子代理；一个子代理跑完再补下一个。
3. 汇总子代理回报：`done` / `partial` / `failed(kind)`；`failed` 里的 `risk` 等 5 分钟、其余看 message；对失败项最多再补跑一次（可交给新的子代理只跑失败的那几条）。
4. 如果用户没指定主题：看各条 `meta.json` 的 `topic` 是否在 `_inbox`；按回报的「主题建议」批量 `kb move <bvid> <主题>`。
5. 主 agent 统一同步 ima：`bash "$KB/scripts/kb" sync-plan` → 逐条上传 → `sync-record`（见 `ima-sync.md`）。
6. 汇报：成功 N 条（字幕 x / ASR y / partial z / 失败 w）、主题分布、哪些失败及原因。

## 子代理提示词模板（复制后替换 `<...>`）

```
你负责把下面这批 B 站视频收进个人知识库（本地 vault）。只做采集 + 写 note.md，不做 ima 同步。

环境：
- KB="<本技能目录绝对路径>"（即 SKILL.md 所在目录，Bash 用 Git Bash）
- 命令：`bash "$KB/scripts/kb" fetch "<bvid>" [--topic <主题>]`，`bash "$KB/scripts/kb" set-transcript <bvid> <txt> --source asr`，`bash "$KB/scripts/kb" show <bvid>`
- note 模板与写作规则：读 `$KB/references/video-note.md` 后严格照做。
- 主题（若给出）：<主题，或写「不传 --topic，落 _inbox，并在回报里给主题建议」>

你负责的条目：
- <bvid1>
- <bvid2>
- ...

每条流程：
1. `bash "$KB/scripts/kb" fetch <bvid> --topic <主题>`（若主题未定则不带 --topic），看返回 JSON 的 status：
   - ok → 读返回的 transcript 路径，写 note.md。
   - no_subtitle → 不要再问，立刻 `bash "$KB/scripts/kb" fetch <bvid> --audio --topic <主题>` 拿 need_asr。
   - need_asr → 用内置转写：ToolSearch tool_names=["AudioTranscribe"]，再 DeferExecuteTool {toolName:"AudioTranscribe", params:{filePath:"<返回的 audio 绝对路径>"}}；把返回文本写到 `$KB/_tmp/asr_<bvid>.txt`（UTF-8 LF），再 `bash "$KB/scripts/kb" set-transcript <bvid> "$KB/_tmp/asr_<bvid>.txt" --source asr`。
     若转写正文去空白后 < 30 字（纯音乐/无人声）：把该条目 meta.json 的 status 改为 "partial"，删掉 audio*.mp3，不写 note.md，回报 partial。
   - cached → 按 ok 处理（可重写 note.md）。
   - risk → 等 5 分钟再试（同一条最多再试 2 次）；仍失败回报 failed: risk。
   - need_login → 回报 need_login，不要自己折腾登录。
   - error → 回报 failed: <message>。
2. 按 video-note.md 写 `<条目目录>/note.md`：frontmatter status: done；章节时间戳必须取自 transcript；ASR 条目写「纠错记录」；写文件用 UTF-8 + LF（Python 用 write_bytes(...encode("utf-8"))）。
3. 不要改 `$KB/scripts/` 下的代码；不要调用任何外部 LLM API；不要读取或打印 $KB/.secrets/bili.json；不要做 ima 上传。

最后只回报一个 JSON 数组（不要贴 note 全文）：
[{"bvid":"BV...","title":"...","status":"done|partial|failed","transcript_source":"caption-human|caption-ai|asr","dir":"<条目目录>","topic_suggest":"技术|ai思考|项目","summary":"一句话结论","error":""}]
```

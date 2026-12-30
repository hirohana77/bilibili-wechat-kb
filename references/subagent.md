# 子代理执行规范（内容处理下沉）

## 为什么这么分工

- **主 agent = 调度者**：路由、预检、派发子代理、ima 同步、发结果卡。**不读** `transcript.txt`、`note.md`、文章正文，只收子代理回的一份 ≤10 行 JSON。
- **子代理 = 干活的**：抓取、转写、读全文、写 note、归档。几万字的 transcript / 全文只活在子代理的上下文里，子代理结束即销毁——下一条链接进来时，主对话里只有前一条的结论卡，不会继承上一条资料的长上下文。
- **ima 同步只由主 agent 做**：账本 `_sync/ima_ledger.json` 只能有一个写者；并发子代理各自写会互相覆盖。子代理一律不做 ima 上传。
- **登录只能主 agent 做**：要把二维码 png 用 `present_files` 给用户扫。主 agent 派发前先 `bash "$KB/scripts/kb" whoami`，`not_logged_in` 就先登录（见 SKILL.md §2）；子代理遇到 `need_login` 直接回报，不要自己折腾。
- **并发**：一条消息里贴了多条链接，就每条派一个子代理，**并发 ≤ 3**；批次同理。子代理类型统一用 `general-purpose`。

## 视频单条模板

主 agent 复制下面整段，替换 `<...>` 后作为子代理任务：

```
你负责把一条 B 站视频收进个人知识库（本地 vault）。只做采集、转写、写 note.md 和归档，不做 ima 同步。

环境：
- KB="<本技能目录绝对路径>"（SKILL.md 所在目录；Bash 用 Git Bash）
- 命令：bash "$KB/scripts/kb" fetch "<输入>" [--topic <主题>]
- 笔记模板与写作规则：先读 $KB/references/video-note.md，严格照做
- 主题：<用户指定的 技术/ai思考/项目；未指定就写「不传 --topic，落 _inbox，读完后按内容判断并用 kb move 归档；拿不准就留在 _inbox」>

用户输入（原样，可能是整段手机分享文案）：<原始串>

流程：
1. bash "$KB/scripts/kb" fetch "<原始串>" [--topic <主题>]，按返回 JSON 的 status 分支，不要跳步：
   - ok：transcript 是 transcript.txt 路径 → 第 2 步。
   - cached：已入库有 transcript，直接读 → 第 2 步（可重写 note）。
   - no_subtitle：不要再问用户，直接 bash "$KB/scripts/kb" fetch <bvid> --audio [--topic <主题>]（带上原主题）→ 得到 need_asr。
   - need_asr：audio 是 mp3 路径，est_asr_points 是估算积分。调用内置转写：
       ToolSearch tool_names=["AudioTranscribe"] → DeferExecuteTool {"toolName":"AudioTranscribe","params":{"filePath":"<audio 绝对路径>"}}
     把返回文本（带 [mm:ss] 时间戳）按 LF 原样写到 $KB/_tmp/asr_<bvid>.txt，再 bash "$KB/scripts/kb" set-transcript <bvid> "$KB/_tmp/asr_<bvid>.txt" --source asr。
     转写正文去空白后 < 30 字（纯音乐/无人声）：不调 set-transcript；把该条目 meta.json 的 status 改成 "partial"，删掉目录里的 audio*.mp3；不写 note.md；直接回报 partial。
     转写被权限/认证拦下（需要用户确认、被拒绝）或工具不可用：回报 failed，error 写 "asr_auth: ..." 或 "asr_unavailable: ..."，不要反复重试。
   - need_login：回报 failed，error "need_login"。
   - risk：风控。等 5 分钟重试一次；仍失败回报 failed，error "risk: ..."。
   - error：回报 failed，error "<kind>: <message>"。
2. 读 transcript 写 <条目目录>/note.md：
   - 按 $KB/references/video-note.md 的模板与规则；frontmatter 从 meta.json 取，status 写 done。
   - transcript 超过约 12000 字时按 [mm:ss] 分段读、逐段记要点再合并，不要一次全塞进上下文。
   - ASR 条目必须写「## 纠错记录」（只改同音错字、专有名词、口癖重复；不改写不润色；逐条记录）。
   - 章节时间戳必须是 transcript 里真实出现过的时间点；首章 00:00；2–12 章。
   - 写文件统一 UTF-8 + LF：Python 用 Path(...).write_bytes(s.encode("utf-8"))，不要用会写 CRLF 的文本写（字节数不符会让 ima 上传被截断）。
   - 同时把 meta.json 的 status 改成 "done"（保留 kb 脚本写好的其他字段）。
3. 若落到了 _inbox 且主题未指定：按内容判断主题，bash "$KB/scripts/kb" move <bvid> <主题>；拿不准就留在 _inbox，topic_suggest 给最接近的一个。
4. 不要做 ima 同步；不要改 $KB/scripts/ 下的代码；不要调用任何外部 LLM API；不要读取或打印 $KB/.secrets/bili.json 的内容。

最后只回报一个 JSON 对象（不要贴 transcript 或 note 正文）：
{"id":"BV...","kind":"video","title":"...","author":"...","status":"done|partial|failed","dir":"<条目目录绝对路径>","topic":"技术|ai思考|项目|_inbox","transcript_source":"caption-human|caption-ai|asr|","chars":0,"chapters":0,"corrected":0,"corrections":"纠错要点简述，如 齐海→极海、NUC→NC；无则空串","meta_line":"时长 mm:ss ｜ 字幕 人工 zh-Hans ｜ 纠错 N 处","one_liner":"一句话结论，≤50 字","error":""}
```

## 公众号单条模板

```
你负责把一篇微信公众号文章收进个人知识库（本地 vault）。只做抓取、改写 note.md 和归档，不做 ima 同步。

环境：
- KB="<本技能目录绝对路径>"（SKILL.md 所在目录；Bash 用 Git Bash）
- 命令：bash "$KB/scripts/kb" wx "<输入>" [--topic <主题>] [--slug <自定义短名>]
- 笔记模板与写作规则：先读 $KB/references/wechat-note.md，严格照做
- 主题：<用户指定；未指定就写「不传 --topic，落 _inbox，读完后按内容判断并用 kb move 归档；拿不准就留在 _inbox」>

用户输入（原样，可能是分享文本）：<原始串>

流程：
1. bash "$KB/scripts/kb" wx "<原始串>" [--topic <主题>]，按返回 JSON：
   - ok：dir 是条目目录，id 形如 wx_xxxxxxxxxxxx，note 是 note.md 路径，带 words / images / math_stripped / headings。
   - cached：已抓过（note 可能还是 draft），读 note 继续第 2 步。
   - failed reason=deleted|blocked、no_title：回报 failed，error "wx_failed: <reason>"，不重试、不换 UA 硬刷。
2. 改写 note.md：
   - frontmatter 填 tags（3–5 个）、summary（≤60 字，说清「讲了什么 + 对谁有用」）、status: done。
   - 在 `## 原文` 前插入 `## 要点`（3–7 条，动词开头，带关键数字/结论）。
   - `## 原文` 下的正文原样保留，不要改写 / 精简 / 补写公式。
   - 同时把 meta.json 的 status 改成 "done"。写文件统一 UTF-8 + LF。
3. 若落到了 _inbox 且主题未指定：按内容判断主题，bash "$KB/scripts/kb" move <wx_id> <主题>；拿不准就留在 _inbox，topic_suggest 给最接近的一个。
4. 不要做 ima 同步；不要改 $KB/scripts/ 下的代码；不要调用任何外部 LLM API；不打印凭据。

最后只回报一个 JSON 对象（不要贴原文或 note 正文）：
{"id":"wx_...","kind":"wechat","title":"...","author":"...","status":"done|failed","dir":"<条目目录绝对路径>","topic":"技术|ai思考|项目|_inbox","words":0,"images":0,"math_stripped":0,"meta_line":"公众号 ｜ 约 N 字 ｜ 图 N 张 ｜ 公式占位 N 处","one_liner":"≤60 字","error":""}
```

## 批量切片模板

主 agent 按 SKILL.md §5 切片后，把下面整段发给每个子代理；流程与规则同「视频单条模板」，只是逐条跑、最后回数组。

```
你负责把下面这批 B 站视频收进个人知识库（本地 vault）。只做采集、转写、写 note.md 和归档，不做 ima 同步。

环境：
- KB="<本技能目录绝对路径>"（SKILL.md 所在目录；Bash 用 Git Bash）
- 逐条流程与全部规则：读 $KB/references/subagent.md 的「视频单条模板」，严格照做（含 fetch 分支、AudioTranscribe、partial 判定、note 模板 $KB/references/video-note.md、UTF-8 LF、不做 ima）。
- 主题：<用户指定；未指定写「不传 --topic，落 _inbox，读完按内容判断后 kb move；拿不准留 _inbox」>
- 某条回报 need_login 就整批停下，把已完成的条目先回上来。

你负责的条目：
- <bvid1>
- <bvid2>
- ...

不要改 $KB/scripts/ 下的代码；不要调用任何外部 LLM API；不要读取或打印 $KB/.secrets/bili.json 的内容。

最后只回报一个 JSON 数组（每条一个对象，字段同单条模板的回报；不要贴 transcript 或 note 正文）：
[{"id":"BV...","kind":"video","title":"...","author":"...","status":"done|partial|failed","dir":"...","topic":"...","transcript_source":"...","chars":0,"chapters":0,"corrected":0,"corrections":"...","meta_line":"...","one_liner":"...","error":""}]
```

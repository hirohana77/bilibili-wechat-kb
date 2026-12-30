# WorkBuddy kb — 个人知识库收件 Skill

把 **B 站视频** 和 **微信公众号文章** 收进本地 Markdown 知识库，由 WorkBuddy 写成结构化笔记，并可选地单向镜像到 ima 知识库。

> 不接任何外部 LLM API：抓取、字幕、转写、对账都是脚本或 WorkBuddy 内置能力；笔记内容由 WorkBuddy agent 读原文后按模板撰写。

## 特性

- **B 站**：自动取字幕（优先级：人工中文 > AI 中文 > 第一条）；无字幕时自动下载音轨，走 WorkBuddy 内置语音转写（AudioTranscribe），不用手动介入
- **公众号**：正文转 Markdown，图片保留 mmbiz 外链；公式降级为 `[式]` 占位
- **主题归档**：`ai思考` / `技术` / `项目`（`_inbox` 为待归类），来源只体现在文件名前缀 `[B站]` / `[公众号]`
- **笔记模板**：要点、带时间戳的章节、追问线索、ASR 纠错记录、全文转录
- **可选 ima 同步**：sha256 对账，增量上传 / 更新 / 换主题 / 删条目；同名 REPLACE 不产生重复
- **批量**：主 agent 切片，子代理并发 ≤ 3
- **本地优先**：`vault/` 是权威副本；凭据只存本机 `kb/.secrets/`

## 工作原理

```
链接 / 手机分享文案 / BV 号
        │  kb fetch · kb wx           纯脚本：抓元信息、字幕/正文、落盘
        ▼
kb/vault/<主题>/<条目>/{meta.json, transcript.txt, note.md}
        │  WorkBuddy 读原文，按 references 模板写 note.md（status: done）
        ▼
kb sync-plan → create_media → PUT → add_knowledge → sync-record
        ▼
ima 知识库（镜像；可选）
```

`skills/kb/` 是给 WorkBuddy agent 的说明书（何时走哪条路、怎么写笔记）；`kb/` 是确定性的命令行工具和数据目录。

## 仓库结构

```
skills/kb/
  SKILL.md              WorkBuddy skill 主文件（路由、流程、硬规则）
  references/
    video-note.md       视频笔记模板与写作规则
    wechat-note.md      公众号笔记模板与写作规则
    ima-sync.md         ima 上传/移动/删除协议与 ledger 说明
    batch.md            批量收 UP 主视频的子代理提示词模板
kb/
  kb                    CLI 入口（自定位，整个 kb/ 可搬走）
  tool/
    kb.py               fetch / wx / move / sync-* 等子命令
    bili.py             B 站客户端（WBI 签名、字幕、音轨）
    wechat.py           公众号文章抓取与转 Markdown
  _sync/
    ima_ledger.example.json   ima 同步账本模板
  vault/                你的笔记（git 忽略，运行时生成）
```

## 前置条件

- **WorkBuddy 客户端**（内置 AudioTranscribe 与 ima MCP 连接器）
- **Python 3.10+**，依赖：`requests`、`segno`、`beautifulsoup4`、`markdownify`
- **ffmpeg** 在 `PATH` 中（无字幕时抽取音轨）
- 可选：WorkBuddy 已连接 **ima**（只用本地可跳过 ima 配置）

## 安装

```bash
git clone https://github.com/hirohana77/workbuddy-kb-skill.git
cd workbuddy-kb-skill

# 1. 装依赖（可用 venv / WorkBuddy 自带的 python 环境）
python -m pip install requests segno beautifulsoup4 markdownify

# 2. 安装 skill 到用户级目录（Windows 下即 C:\Users\<you>\.workbuddy\skills\kb）
mkdir -p ~/.workbuddy/skills
cp -r skills/kb ~/.workbuddy/skills/kb

# 3. 指定 Python 并自检（kb/kb 默认用 python3 / python，可用 KB_PYTHON 覆盖）
export KB_PYTHON=/path/to/python
bash kb/kb whoami
```

**必改两处路径**：把 clone 下来的 `kb/` 放到固定位置（如 `/c/Users/you/kb`），然后改：

1. `~/.workbuddy/skills/kb/SKILL.md` §0 的 `KB="<你的 kb 目录绝对路径>"`
2. `~/.workbuddy/skills/kb/references/batch.md` 子代理模板里的 `KB="..."`（只有批量收件才用到）

### 登录 B 站

B 站接口需要登录态（`SESSDATA`）：

```bash
bash kb/kb login --timeout 300
```

终端/图片展示 `kb/_tmp/bili_qr.png`，用 B 站手机 App 扫码并确认。也可以在 WorkBuddy 对话里直接说「登录 B 站」，由 skill 后台执行并展示二维码。凭据写入 `kb/.secrets/bili.json`，不会进 git、笔记和 ima。

### 配置 ima（可选）

1. 在 ima 里新建一个知识库，库内建 5 个文件夹：`ai思考`、`技术`、`项目`、`_inbox`、`_trash`
2. 复制模板并填入自己的 id（可通过 WorkBuddy 的 ima 连接器查询知识库与文件夹 id）：

   ```bash
   cp kb/_sync/ima_ledger.example.json kb/_sync/ima_ledger.json
   ```

   ```json
   {
     "version": 2,
     "kb_id": "ima_kb_你的库id",
     "kb_name": "你的库名",
     "folders": {
       "ai思考": "folder_…",
       "技术": "folder_…",
       "项目": "folder_…",
       "_inbox": "folder_…",
       "_trash": "folder_…"
     },
     "items": {}
   }
   ```

3. `bash kb/kb sync-plan` 能正常输出 `plan` 即配置成功

## 使用

skill 装好后，在 WorkBuddy 新对话里直接贴链接即可，它会自动加载：

| 你说 | 它会做 |
|---|---|
| 「收进知识库：`https://www.bilibili.com/video/BV...`」 | 抓字幕/转写 → 写 note → 归主题 → 同步 ima |
| 「这篇公众号入库：`https://mp.weixin.qq.com/s/...`」 | 抓正文转 md → 补要点 → 同步 ima |
| 「把这个 UP 的视频批量收了：`https://space.bilibili.com/<mid>`」 | 拉稿件列表 → 子代理并发采集（≤3）→ 统一同步 |
| 「这条归到技术」/「这条是测试，删掉」 | `kb move` / 删本地 + ima 移到 `_trash` |
| 「同步到 ima」 | 按 `sync-plan` 增量上传 |

手机分享文案（含短链）可整段原样粘贴。不想同步 ima 时说一句「先不同步」即可。

### 常用命令

```bash
KB=/path/to/kb

"$KB/kb" login [--timeout 300]            # 扫码登录 B 站
"$KB/kb" whoami                           # ok / not_logged_in
"$KB/kb" fetch "<链接|BV号|分享文案>" [--topic 技术] [--audio] [--force]
"$KB/kb" wx "<链接>" [--topic 技术] [--slug 短名] [--force]
"$KB/kb" arc <mid> [--limit N]            # 列出 UP 主稿件
"$KB/kb" show <bvid>                      # 查看条目 meta
"$KB/kb" set-transcript <bvid> <txt> [--source asr]
"$KB/kb" move <bvid|wx_id> <主题>          # 改主题（可与 ima move 联动）
"$KB/kb" sync-plan                        # 对账：upload/update/move/rekey/no_folder
"$KB/kb" sync-record <note.md> <media_id> # 上传成功后回填账本
"$KB/kb" sync-remove <note.md|relpath>    # 从账本移除
```

### 产物长什么样

```markdown
---
id: bl_BV1xx411c7mD
title: 视频标题
source: bilibili
topic: 技术
url: https://www.bilibili.com/video/BV1xx411c7mD
author: UP 主名
duration: 1240
transcript_source: caption-human   # 或 caption-ai / asr
tags: [Agent, 工程实践, 知识管理]
summary: 120–250 字说清「讲了什么 + 对谁有用 + 核心结论」
status: done
---

## 要点
## 章节          （带 [mm:ss] 时间戳与 ?t= 链接）
## 追问线索
## 纠错记录      （仅 ASR 条目）
## 原文字幕
```

完整模板与规则见 `skills/kb/references/`。

## ima 同步说明

- 单向：本地 → ima；只上传 `status: done` 的 `note.md`（不传 transcript、不传 draft/partial）
- `sync-plan` 输出：`upload` / `update` / `move` / `rekey` / `no_folder`，以及 `orphans`、`skipped`
- 上传三步：`create_media` → 预签名 URL `PUT`（HTTP 200 且上传字节数一致）→ `add_knowledge`（`DUPLICATE_NAME_STRATEGY_REPLACE`）→ `kb sync-record`
- 同一文件覆盖后 `media_id` 会变，账本永远记录最新值
- ima 没有删除接口：删除 = 把 `media_id` 移到 `_trash` 文件夹，彻底删除需在 ima 客户端手动操作

详细参数和 curl 模板见 `skills/kb/references/ima-sync.md`。

## 已知限制与注意

- 公众号公式是 MathJax SVG，抓取后统一变成 `[式]` 占位；图片是 mmbiz 外链，不下载
- B 站风控严格（`-352/-412/-509/-799`、HTTP 412）：请求串行限速，批量并发 ≤3，触发后等 5 分钟
- `note.md` 必须 UTF-8 + LF 写入：CRLF 会让字节数与 `create_media(file_size)` 不符，上传被截断
- 无字幕走 ASR 会消耗 WorkBuddy 积分（实测约 0.116 积分/秒，≈7 积分/分钟）；纯音乐/无人声转写为空时标 `partial` 跳过
- 大笔记（>50 KB）在 ima 里解析需要 20–30 秒，期间搜不到属正常

## 隐私

`vault/`、`kb/_sync/ima_ledger.json`、`kb/.secrets/`、`kb/_tmp/` 均已加入 `.gitignore`，笔记内容与凭据不会进入仓库。

## License

MIT

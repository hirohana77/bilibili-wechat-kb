<p align="center"><img src="icon.png" width="112" height="112" alt="bilibili-wechat-kb icon"></p>

# B站与公众号文章知识库 · bilibili-wechat-kb

> **WorkBuddy Skill**：把 **B 站视频** 和 **微信公众号文章** 收进本地 **Markdown 知识库**——自动抓字幕 / 音频转写，写成结构化笔记（要点 · 章节 · 追问线索 · 纠错记录），按主题归档，可选镜像同步到 **ima** 知识库。

**关键词**：B站笔记 · B站视频转文字 · 字幕提取 · 视频总结 · 公众号文章转 Markdown · 微信文章收藏 · 个人知识库 · 知识管理 · ima 同步 · WorkBuddy Skill
**English**: Bilibili video notes · WeChat Official Account article to Markdown · transcript & ASR · personal knowledge base · ima sync · WorkBuddy skill

---

## 它解决什么问题

- 刷到有价值的 B 站视频，只看一遍记不住 → 发链接给 WorkBuddy，自动生成可检索的结构化笔记
- 公众号长文想收藏又怕删帖 → 存成本地 Markdown，要点 + 原文都在
- 所有文件都是本地 `.md`，不被平台锁定；需要全局语义检索时再镜像到 ima

**对话里直接这样说**（把链接换成你要收的）：

- 「收进知识库：`https://www.bilibili.com/video/BV...`」
- 「这篇公众号入库：`https://mp.weixin.qq.com/s/...`」
- 「把这个 UP 的视频批量收了：`https://space.bilibili.com/<mid>`」
- 「这条归到技术」「同步 ima」「把这条测试条目删掉」

## 功能特性

| 能力 | 说明 |
|---|---|
| B 站视频 | 支持视频链接 / BV 号 / `b23.tv` 短链 / 整段手机分享文案 / 多 P；字幕优先级：人工中文 > AI 中文 > 第一条 |
| 无字幕视频 | 自动下载音轨，调 WorkBuddy 内置语音转写（AudioTranscribe）；纯音乐/无人声自动跳过 |
| 公众号文章 | 正文转 Markdown，图片保留 mmbiz 外链；公式是 MathJax SVG，降级为 `[式]` 占位 |
| 结构化笔记 | 要点、带 `[mm:ss]` 时间戳的章节、追问线索、ASR 纠错记录、全文转录 |
| 主题归档 | `ai思考` / `技术` / `项目`，拿不准先落 `_inbox`，读完再 `kb move` 归档 |
| ima 镜像同步 | 单向 本地 → ima：sha256 对账，增量上传 / 更新 / 换主题 / 删条目，同名覆盖不产生重复 |
| 批量采集 | 按 UP 主拉稿件清单，子代理并发 ≤ 3；B 站风控自动退避 |
| 上下文隔离 | 每条资料的抓取、转写、写笔记都在独立子代理里完成，只回传一小段结果；主对话不积累长 transcript，下一条资料不带上一条的上下文 |
| 零外部 LLM API | 抓取、字幕、对账由本地脚本完成；笔记由 WorkBuddy 本身撰写，不接第三方模型 API |

## 安装

**方式 A：在 WorkBuddy 技能市场（SkillHub）搜索安装**

搜索 `bilibili-wechat-kb` 或「B站与公众号文章知识库」，点击安装即可；首次使用按提示补装 Python 依赖。

**方式 B：GitHub 手动安装**

```bash
# 整个仓库就是一个技能目录，clone 到 WorkBuddy 的 skills 目录
git clone https://github.com/hirohana77/bilibili-wechat-kb.git ~/.workbuddy/skills/bilibili-wechat-kb
cd ~/.workbuddy/skills/bilibili-wechat-kb

# 安装 Python 依赖（需 Python 3.10+；可用 venv 或 WorkBuddy 自带环境）
python -m pip install -r scripts/requirements.txt

# 自检：输出 ok 或 not_logged_in 都说明脚本可用
bash scripts/kb whoami
```

前置条件：

- **WorkBuddy 客户端**（内置 AudioTranscribe；ima 同步用到 ima 连接器）
- **Python 3.10+**：`requests`、`segno`、`beautifulsoup4`、`markdownify`
- **ffmpeg** 在 `PATH` 中（无字幕视频抽音轨用）
- Windows 下用 Git Bash 执行命令；`~` 即 `C:\Users\<你的用户名>`

## 首次配置

### 1. 登录 B 站（必需）

B 站接口需要登录态：

```bash
bash scripts/kb login --timeout 300
```

按提示用 B 站手机 App 扫码并确认（也可以在对话里说「登录 B 站」，由技能展示二维码）。凭据仅存本目录 `.secrets/bili.json`，已加入 `.gitignore`，不会被打印或上传。

### 2. 配置 ima 同步（可选）

只存本地可以跳过这一步。要同步 ima：

1. 在 ima 里新建一个知识库，库内建 5 个文件夹：`ai思考`、`技术`、`项目`、`_inbox`、`_trash`
2. 复制模板并填入你的 `kb_id` 与 5 个 folder id（可通过 WorkBuddy 的 ima 连接器查询）：

   ```bash
   cp _sync/ima_ledger.example.json _sync/ima_ledger.json
   ```

3. `bash scripts/kb sync-plan` 正常输出 `plan` 即配置成功

## 使用

### 对话方式（推荐）

安装后直接在 WorkBuddy 里发链接，技能会自动触发：

| 你说 | 它会做 |
|---|---|
| 「收进知识库：`https://www.bilibili.com/video/BV...`」 | 抓字幕 / 转写 → 写 `note.md` → 判断主题 → 同步 ima |
| 「这篇公众号入库：`https://mp.weixin.qq.com/s/...`」 | 正文转 Markdown → 补要点 → 同步 ima |
| 「把这个 UP 的视频批量收了」 | 拉稿件列表 → 子代理并发采集（≤3）→ 统一同步 |
| 「这条归到技术」 | `kb move` 移动本地目录，并联动移动 ima 文件夹 |
| 「同步到 ima」 | 按 `sync-plan` 增量上传 / 更新 |
| 「把这条删掉」 | 删本地目录 + ima 移到 `_trash` |
| 「之前存过的 XX 在哪」 | 搜 ima 或本地 `vault/` |

### 命令行方式

```bash
KB=~/.workbuddy/skills/bilibili-wechat-kb

bash "$KB/scripts/kb" login [--timeout 300]             # 扫码登录 B 站
bash "$KB/scripts/kb" whoami                            # ok / not_logged_in
bash "$KB/scripts/kb" fetch "<链接|BV号|分享文案>" [--topic 技术] [--audio] [--force]
bash "$KB/scripts/kb" wx "<链接>" [--topic 技术] [--slug 短名] [--force]
bash "$KB/scripts/kb" arc <mid> [--limit N]             # 列出 UP 主稿件
bash "$KB/scripts/kb" show <bvid>                       # 查看条目 meta
bash "$KB/scripts/kb" set-transcript <bvid> <txt> [--source asr]
bash "$KB/scripts/kb" move <bvid|wx_id> <主题>           # 改主题
bash "$KB/scripts/kb" sync-plan                         # 对账：upload/update/move/rekey/no_folder
bash "$KB/scripts/kb" sync-record <note.md> <media_id>  # 上传成功后回填账本
bash "$KB/scripts/kb" sync-remove <note.md|relpath>     # 从账本移除
```

`fetch` / `wx` / `arc` / `sync-plan` 输出 JSON，方便脚本或 agent 消费。

## 目录结构与数据

仓库根就是技能目录，运行时数据也保存在这里（自包含，整个目录可备份、可迁移）：

```
bilibili-wechat-kb/
├── SKILL.md                技能说明（WorkBuddy 读取的流程与规则）
├── manifest.yaml           技能元数据（SkillHub / 技能市场）
├── icon.png                技能图标（512×512）
├── references/             笔记模板与协议细节
│   ├── video-note.md       视频笔记模板：要点 / 章节 / 追问 / ASR 纠错
│   ├── wechat-note.md      公众号笔记模板
│   ├── ima-sync.md         ima 上传、移动、删除与 ledger 结构
│   └── subagent.md         子代理执行规范与提示词模板（视频 / 公众号 / 批量切片）
├── scripts/
│   ├── kb                  命令行入口（自定位）
│   ├── kb.py / bili.py / wechat.py
│   └── requirements.txt
├── _sync/ima_ledger.example.json    ima 账本模板
├── vault/                  ← 你的笔记（运行时生成，git 忽略）
├── _sync/ima_ledger.json   ← ima 同步账本（运行时生成，git 忽略）
├── _tmp/                   ← 临时文件（git 忽略）
└── .secrets/bili.json      ← B 站登录凭据（git 忽略）
```

每条笔记的目录形如 `vault/<主题>/<日期>_<标题>/`，内含：

- `note.md`：给 WorkBuddy 和 ima 读的结构化笔记
- `meta.json`：元数据（标题、UP、时长、字幕来源、主题、`ima_title` 等）
- `transcript.txt`：字幕 / 转写原文（仅视频条目）

`note.md` 结构预览：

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
## 章节          （带 [mm:ss] 时间戳与 ?t= 跳转链接）
## 追问线索
## 纠错记录      （仅 ASR 条目）
## 原文字幕
```

完整写作规则见 `references/`。

## ima 同步说明

- **单向**：本地 `vault/` 是权威副本，ima 只是镜像；只上传 `status: done` 的 `note.md`
- **三步上传**：`create_media` → 预签名 URL `PUT`（校验 HTTP 200 且上传字节数与 `file_size` 一致）→ `add_knowledge`（`DUPLICATE_NAME_STRATEGY_REPLACE`）→ `kb sync-record`
- **对账**：`sync-plan` 输出 `upload` / `update` / `move` / `rekey` / `no_folder`，以及 `orphans`、`skipped`
- **删除**：ima 没有删除接口，删除 = 把条目移到 `_trash` 文件夹，彻底删除需在 ima 客户端手动操作
- 同名覆盖后 `media_id` 会变，账本始终记录最新值

详细参数与 curl 模板见 `references/ima-sync.md`。

## 已知限制

- 公众号公式是 MathJax SVG，抓取时统一变成 `[式]` 占位；图片是 mmbiz 外链，不下载
- B 站风控严格（`-352 / -412 / -509 / -799`、HTTP 412）：脚本已串行限速，批量并发 ≤3，触发后退避 5 分钟
- 无字幕 ASR 会消耗 WorkBuddy 积分（实测约 0.116 积分/秒，≈7 积分/分钟）
- 纯音乐 / 无人声视频转写为空，会标记 `partial` 跳过，不写笔记
- 大笔记（>50 KB）在 ima 解析需要 20–30 秒，期间搜不到属正常
- 依赖 WorkBuddy 客户端能力（AudioTranscribe、ima 连接器）

## 隐私

`vault/`、`_sync/ima_ledger.json`、`_tmp/`、`.secrets/` 均已加入 `.gitignore`，笔记内容与凭据不会进入仓库。技能不向任何第三方服务上传数据。

## License

[MIT](LICENSE)

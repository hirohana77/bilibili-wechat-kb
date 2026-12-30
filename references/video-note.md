# 视频 note.md 模板与写作规则

写入 `<条目目录>/note.md`（与 `meta.json`、`transcript.txt` 同目录）。UTF-8 + LF（`write_bytes`）。

## 模板

```markdown
---
id: bl_BV1xx411c7mD
title: 视频标题（多 P 时带「（P2 分P名）」）
source: bilibili
topic: 技术
url: https://www.bilibili.com/video/BV1xx411c7mD
author: UP 主名
author_mid: 12345
published: 2026-11-02
collected: 2026-12-30
duration: 1240
transcript_source: caption-human
subtitle_lan: zh-Hans
tags: [Agent, 工程实践, 知识管理]
summary: 120–250 字，说清「讲了什么 + 对谁有用 + 核心结论」。
status: done
---

## 要点

- 动词开头，3–5 条；每条一句结论，能带数字就带数字
- 只写视频里讲过的，不补外部知识

## 章节

| 时间 | 标题 | 概要 |
|---|---|---|
| [00:00](https://www.bilibili.com/video/BV1xx411c7mD?t=0) | 开场：为什么做这件事 | 一两句概括这一章讲了什么 |
| [03:12](https://www.bilibili.com/video/BV1xx411c7mD?t=192) | 核心方法 | 一两句概括 |

## 追问线索

- 没看过视频的人最可能追问的 2–4 个问题或可深挖点（带 `[mm:ss]` 锚点更好）

## 纠错记录

- 齐海 → 极海：[02:15] 标题与简介均为「极海Channel」，ASR 同音误写

## 原文字幕

[00:00] 第一句……
[00:03] 第二句……
```

多 P 视频：`url` 写成 `https://www.bilibili.com/video/BV.../?p=2`，章节链接的 `?t=` 前加 `&p=2`，`id` 为 `bl_<bvid>_p2`。

## Frontmatter 字段来源（全部来自 `meta.json`，照抄即可）

| 字段 | meta.json 键 / 规则 |
|---|---|
| id / title / source / topic / url / author / author_mid / published / collected / duration | 同名键 |
| transcript_source | `caption-human` / `caption-ai` / `asr`（meta 同名键） |
| subtitle_lan | meta 同名键；ASR 条目没有就省略这一行 |
| tags | 你写：3–5 个，领域/主题/方法词，中文为主 |
| summary | 你写：120–250 字 |
| status | 固定 `done`（partial 条目不写 note） |

`meta.json` 的 `status` 保持脚本写的 `ok`，不用改。

## 写作规则

**要点**：3–5 条，动词开头（「拆解了…」「对比了…」「指出…」），每条独立成立；按重要性排，不按视频顺序。

**章节**：
- 2–12 章；约 180 秒一章（短视频 1–3 章即可）；首章必须 `00:00`。
- `start` 必须是 `transcript.txt` 里真实出现过的 `[mm:ss]` 时间戳；`t=` 参数 = 该时间的秒数。
- 标题 6–14 字点出这一章主题，不要「第一部分」这种空标题；概要 ≤ 40 字，写结论不写「讲了……」。
- 一章内容跨多行时间戳时，用该章第一行的开始时间。

**追问线索**：2–4 条，写成「没看过视频的观众看到标题后最想问的问题」；已能回答的也可以写成「为什么…？」的深挖方向；能带时间锚点就带。

**纠错记录（仅 `transcript_source: asr` 才写这一节）**：
- 只改三类：同音错字、专有名词（人名/产品/地名/术语，参照标题、简介、UP 分区、上下文的正确写法）、口癖重复（的「嗯/啊/就是说」）。
- 不改写、不润色、不合并句子、不删正常内容；`transcript.txt` 保持转写原样，纠错只体现在 note 正文里。
- 格式：`- 原词 → 改后：[mm:ss] 依据（如「标题写的是…」/「专名拼写」）`；没改就不写这一节。
- 第一遍扫读时把明显的专名错写列出来逐一核对；宁少改不多改。

**原文**：
- 标题写 `## 原文字幕`，下面是 transcript 原文（`[mm:ss] 文本` 行），把已确认的 ASR 错字改掉，其余保持原样。
- transcript 很长（>300 行）也要整份附上，不截断、不省略（ima 侧靠全文检索）。
- 写之前通读全文：超过约 12000 字时按 `[mm:ss]` 分段读（每段 10–15 分钟量），逐段记要点，再合并成最终章节。

## 自检

- [ ] `[mm:ss]` 在 transcript 里都能找到；首章 00:00；链接 `?t=` 秒数对得上
- [ ] summary 120–250 字；要点 3–5 条；章节 2–12 个
- [ ] ASR 条目有纠错记录；字幕条目没有这一节
- [ ] 文件 LF 换行，frontmatter `status: done`

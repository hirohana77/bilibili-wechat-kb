# 公众号 note.md 模板与写作规则

`kb wx` 已生成 `note.md`（frontmatter + `## 原文`）与 `meta.json`。你的活是：读原文 → 补 frontmatter 的 `tags / summary / status` → 在 `## 原文` 前插入 `## 要点` → 把 `meta.json` 的 `status` 改成 `done`。**`## 原文` 下的正文一字不动。**

## 生成时的样子

```markdown
---
id: wx_1a2b3c4d5e6f
title: 万字长文：AI Infra 与内存墙——从 HBM 瓶颈到注意力架构演进
source: wechat
topic: 技术
url: https://mp.weixin.qq.com/s/YpPQ-BK3cxxqPTZHHBkdHA
author: 腾讯技术工程
article_author: 腾讯程序员
published: 2026-12-30
collected: 2026-12-30
words: 36260
images: 38
math_stripped: 259
tags: []
summary: ""
status: draft
---

## 原文

（脚本转好的正文 markdown；公式位置是 `[式]`；图片是 `![alt](https://mmbiz.qpic.cn/...)`）
```

## 改完的样子

```markdown
---
（同上，改这三行）
tags: [AI Infra, 内存墙, KV Cache, 推理优化]
summary: 60 字以内，说清「讲了什么 + 对谁有用」。
status: done
---

## 要点

- **要点标题**：一句结论，带关键数字或对比（3–7 条，按原文顺序或重要性）
- **要点标题**：……

## 原文

（原样保留）
```

## 写作规则

**要点** 3–7 条：
- 每条 `- **短标题**：一句结论`，动词开头或名词短语 + 结论；优先保留原文的数字、架构名、对比结论。
- 只写原文有的，不补外部知识、不评价、不写成读后感。
- 长文按 `## Part 0X · 标题` / `## 一级标题` 的脉络覆盖主要论点，不要只总结开头。

**summary**：≤ 60 字，一句话：这篇讲了什么 + 对谁有用（例：「梳理大模型推理的内存瓶颈与 KV Cache 优化路线，适合做推理优化的工程师」）。不要营销腔。

**tags**：3–5 个，主题词/技术名词/方法名；中英混排按原文习惯（如 `KV Cache`、`推理优化`）。

**原文保真**：
- `## 原文` 之下不要改动、删减、重排；不要试图把 `[式]` 还原成公式或补写解释（想补充就在要点里说一句「原文含 N 处公式，看原链接」）。
- 图片保留 mmbiz 原链，不要下载、不要改成其他地址。
- 原文里的 `Part 0X`、表格、引用块保持原样。

**公式/图片损失要在回复里点明**：`meta.math_stripped > 0` 时告诉用户有多少处公式变成了 `[式]` 占位，需要细节看原文链接。

## 自检

- [ ] frontmatter：`tags` 非空、`summary` ≤60 字、`status: done`
- [ ] `## 要点` 在 `## 原文` 之前；`## 原文` 正文与生成时一致
- [ ] `meta.json` 的 `status` 也是 `done`
- [ ] 文件 LF 换行（UTF-8 字节写）

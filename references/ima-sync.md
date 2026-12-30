# ima 同步协议（本地 → ima，单向）

目标库：你的 ima 知识库（`kb_id` 与各主题 folder 映射都在 `_sync/ima_ledger.json`，运行时以 `kb sync-plan` 输出为准）。库内根文件夹 = 主题：

| 主题 | folder_id |
|---|---|
| ai思考 | `folders["ai思考"]` |
| 技术 | `folders["技术"]` |
| 项目 | `folders["项目"]` |
| _inbox | `folders["_inbox"]` |
| _trash | `folders["_trash"]` |

首次使用：先 `cp _sync/ima_ledger.example.json _sync/ima_ledger.json`，把 `kb_id` 与 5 个 `folders` 填成你自己 ima 知识库/文件夹的 id；不打算同步 ima 就整节跳过（`sync-plan` 会报缺配置，按 §4 说明跳过即可）。

ima 里只放 `status: done` 的 `note.md`（不传 transcript.txt、不传 draft/partial）。ima 显示名 = `meta.ima_title`，带来源前缀：`[B站] 标题.md` / `[公众号] 标题.md`。

## 0. 工具加载

ima 工具是延迟工具，先 `ToolSearch` 再 `DeferExecuteTool`：

```
ToolSearch tool_names:
  ["mcp__ima-mcp__create_media", "mcp__ima-mcp__add_knowledge"]     # 上传必需
  ["mcp__ima-mcp__move_knowledge", "mcp__ima-mcp__search_knowledge_chunk_pro"]  # 换文件夹 / 检索验证时再加
```

连接器断开或工具不可用时，调 `workbuddy_request_mcp_connection`（server=`ima-mcp`），等授权后重试；不要伪造结果。

## 1. 对账

```bash
bash "$KB/scripts/kb" sync-plan
```

输出示例（节选）：

```json
{
  "kb_id": "<kb_id>",
  "folders": { "技术": "<folder_id:技术>", "_trash": "<folder_id:_trash>", "...": "..." },
  "counts": { "upload": 1, "orphan": 0, "skipped": 0 },
  "plan": [
    { "path": "vault/技术/2026-12-30_示例条目/note.md",
      "topic": "技术", "folder_id": "<folder_id:技术>",
      "ima_title": "[公众号] 示例标题.md",
      "sha256": "5497…d366", "bytes": 76610, "action": "upload", "reason": "新条目" }
  ],
  "orphans": [],
  "skipped": []
}
```

| action | 含义 | 动作 |
|---|---|---|
| `upload` | ledger 没有记录 | 走 §2 三步上传 |
| `update` | 同路径 sha256 变了 | 走 §2 三步上传（REPLACE 覆盖） |
| `move` | `kb move` 换主题：旧路径成孤儿、新路径按 sha256 对上，带 `old_path / media_id / src_folder_id` | `move_knowledge` → 目标 `folder_id`，再 `kb sync-record` 新路径（§4） |
| `rekey` | 只是条目目录改名、文件夹没变，带 `old_path / media_id` | 只 `kb sync-record` 新路径，不动 ima |
| `no_folder` | `ledger.folders` 里没有该主题 | 报给用户，别上传 |
| `orphans[]` | ledger 有但本地 note 已不存在 | 只汇报；用户确认不要了 → §5 移到 `_trash` 并 `sync-remove` |
| `skipped[]` | frontmatter `status` 不是 `done` | 不传 |

注意：`sync-plan` 只看 note 的 frontmatter `status`；视频 note 的 `status: done`，公众号 note 要你把 `status` 改成 `done` 才会进 plan。

## 2. 三步上传

### 第 1 步：create_media（拿 media_id 和预签名地址）

`DeferExecuteTool`：

```json
{
  "toolName": "mcp__ima-mcp__create_media",
  "params": {
    "knowledge_base_id": "<kb_id>",
    "file_name": "<meta.ima_title>",
    "file_size": 76610,
    "content_type": "text/markdown",
    "file_ext": "md",
    "apply_upload_mode": 1
  }
}
```

- `file_size` 必须是 `note.md` 的**实际字节数**（`wc -c` / `os.path.getsize`），不是字符数。
- `file_name` 用 `ima_title`（含全角「：」「——」没问题）。

返回（JSON 字符串，解析后）：

```json
{
  "media_id": "markdown_cls1_1ab285af…_867c7eee…46591",
  "cos_credential": null,
  "upload_mode": 1,
  "upload_url": {
    "presigned_url": "https://ima-…cos.ap-shanghai.myqcloud.com/…md?q-sign-algorithm=sha1&…&q-signature=…",
    "url_expired_ts": "1798668374",
    "auth_headers": {
      "Content-Length": "76610",
      "Content-Type": "text/markdown",
      "x-cos-acl": "private"
    }
  }
}
```

### 第 2 步：curl PUT 上传（12 小时内有效，立刻传）

在 `note.md` 所在目录执行（curl 由 Bash 工具调用）：

```bash
URL='<presigned_url 原样，单引号包住>'
curl -sS -X PUT \
  -H 'Content-Type: text/markdown' \
  -H 'Content-Length: 76610' \
  -H 'x-cos-acl: private' \
  --data-binary @note.md \
  -w "HTTP=%{http_code} uploaded=%{size_upload}\n" \
  -o /dev/null "$URL"
```

- 三个 header 必须与 `auth_headers` 完全一致（有别的头就照抄别的）；`Content-Length` 等于 `file_size`。
- 成功输出：`HTTP=200 uploaded=76610`。`uploaded` 必须等于 `file_size`；不是就重新 `create_media` 再来，不要带旧 media_id 去 `add_knowledge`。
- 常见失败：`HTTP=403`（签名/头不一致或 URL 过期）、`HTTP=400`（长度不符，多半是文件被写成 CRLF）。
- 不要用 `-d/@` 以外的编码方式；不要添加 `Content-Encoding`。

### 第 3 步：add_knowledge 入库（REPLACE 幂等）

`DeferExecuteTool`：

```json
{
  "toolName": "mcp__ima-mcp__add_knowledge",
  "params": {
    "knowledge_base_id": "<kb_id>",
    "media_id": "<第 1 步的 media_id>",
    "folder_id": "<plan 里的 folder_id>",
    "duplicate_name_strategy": "DUPLICATE_NAME_STRATEGY_REPLACE"
  }
}
```

- 始终带 `DUPLICATE_NAME_STRATEGY_REPLACE`：同文件夹同名 = 覆盖旧版，库里仍只有 1 条。
- 覆盖后 **media_id 换成新的**（= 本次 `create_media` 的 media_id）；ledger 用新 id。
- 不加 REPLACE（默认 SAVE）会生成重名副本——不要用。

### 第 4 步：回填 ledger（必做）

```bash
bash "$KB/scripts/kb" sync-record "vault/技术/2026-12-30_示例条目/note.md" "<media_id>"
```

- 自动计算 `sha256 / bytes / version`、读 `meta.json` 得到 `topic / folder_id / ima_title`、`status: active`。
- 同一 `media_id` 若登记在新路径下，旧路径记录自动删除（`kb move` 后重登记用）。
- 再跑 `bash "$KB/scripts/kb" sync-plan`，该条应不再出现在 `plan` 里。

## 3. 验证（可选）

```json
DeferExecuteTool {
  "toolName": "mcp__ima-mcp__search_knowledge_chunk_pro",
  "params": { "query": "文中一个独特关键词", "knowledge_base_ids": ["<kb_id>"], "top_k": 3 }
}
```

- 大文件（76 KB）解析要 20–30 秒（`media_state=1`），期间搜不到正常；稍等再查，别当失败重传。
- `rerank_score`、`doc_id` 不用展示给用户。

## 4. 换主题（move）

`sync-plan` 的 `move` 项：

1. `DeferExecuteTool` `mcp__ima-mcp__move_knowledge`：

```json
{
  "src_knowledge_base_id": "<kb_id>",
  "dst_knowledge_base_id": "<kb_id>",
  "dst_folder_id": "<plan 项的目标 folder_id>",
  "infos": [{ "media_id": "<plan 项的 media_id>" }]
}
```

返回 `move_results[media_id].ret_code == 0` 即成功。

2. `bash "$KB/scripts/kb" sync-record "<新路径 note.md>" <media_id>`：自动删旧路径记录、保留 version。

`rekey` 项不需要调 ima，直接第 2 步。

## 5. 删除（移入 `_trash`）

ima 没有删除接口，`_trash` 是库内一个普通文件夹：

1. `move_knowledge`：`dst_folder_id = folders._trash`（`folders._trash`），`ret_code=0`。
2. `bash "$KB/scripts/kb" sync-remove "vault/旧主题/旧目录/note.md"`（本地目录删了也能按相对路径删）。
3. 汇报时说明：ima 侧只是移到回收站，彻底删除需用户在 ima 客户端手动操作。

如果本地目录还在、也要删：只删该条目目录（`vault/<主题>/<条目>/`），不要动主题目录。

## 6. ledger 结构（`_sync/ima_ledger.json`，v2）

```json
{
  "version": 2,
  "kb_id": "<kb_id>",
  "kb_name": "<你的知识库名>",
  "folders": { "ai思考": "folder_…", "技术": "folder_…", "项目": "folder_…", "_inbox": "folder_…", "_trash": "folder_…" },
  "items": {
    "vault/技术/<条目>/note.md": {
      "kb_id": "<kb_id>",
      "folder": "技术",
      "folder_id": "folder_…",
      "media_id": "markdown_cls1_…",
      "ima_title": "[B站] 标题.md",
      "sha256": "…",
      "bytes": 12345,
      "version": 1,
      "status": "active",
      "synced_at": "2026-12-30T18:06:27+08:00"
    }
  }
}
```

- 键 = `note.md` 相对 `kb/` 的路径（正斜杠）。不要手工改，统一走 `sync-record` / `sync-remove`。
- `version`：每次内容变化 +1；`move/rekey` 不涨版本。

## 7. 已知限制

- `ima` 无删除 API；`_trash` 只是兜底。
- 同名 REPLACE 依赖 `file_name` 完全一致；改了 `ima_title` 会被当成新文件（旧条目按 orphan 处理，需要手工移 `_trash`）。

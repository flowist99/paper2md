# MinerU v4 精准解析 API 参考

> 已用真实 token 实测核验（2026-08）。字段名与流程均为实测结果，与官方文档、官方 SDK 一致。

## 认证

所有 API 接口请求头需带：

```
Authorization: Bearer <Token>
```

## 本地文件解析完整流程（本 skill 采用）

> 关键：`file-urls/batch` 同时负责「申请上传地址 + 创建解析任务」，返回的 `batch_id` 就是解析任务 ID，**没有独立的提交步骤**。

1. `POST /api/v4/file-urls/batch` —— 请求体携带解析参数，返回 `data.batch_id` 与 `data.file_urls`
2. `PUT` 文件原始字节到 `file_urls[i]`（**不要带 Content-Type 头**，否则 OSS 报 SignatureDoesNotMatch）
3. `GET /api/v4/extract-results/batch/{batch_id}` —— 轮询至 `state == done` / `failed`
4. 下载 `full_zip_url`，解压得 `full.md` 等

### 1. 申请上传地址 + 创建解析任务

```
POST https://mineru.net/api/v4/file-urls/batch
```

请求体（本地单文件示例）：

```json
{
  "files": [
    { "name": "paper.pdf", "data_id": "可选", "is_ocr": false, "page_ranges": "可选" }
  ],
  "model_version": "vlm",
  "language": "ch",
  "enable_table": true,
  "enable_formula": true,
  "extra_formats": ["docx", "html"]
}
```

字段说明：

| 层级 | 字段 | 类型 | 默认 | 说明 |
|------|------|------|------|------|
| 顶层 | `files` | array | 必填 | 文件列表，每个元素为对象（见下） |
| 顶层 | `model_version` | string | `pipeline` | `pipeline` / `vlm` / `MinerU-HTML` |
| 顶层 | `language` | string | `ch` | 文档语言，如 `ch` / `en` |
| 顶层 | `enable_table` | bool | `true` | 是否识别表格 |
| 顶层 | `enable_formula` | bool | `true` | 是否识别公式 |
| 顶层 | `extra_formats` | [string] | 空 | 额外导出：`docx` / `html` / `latex` |
| 文件项 | `name` | string | 必填 | 文件名 |
| 文件项 | `data_id` | string | 可选 | 自定义数据 ID |
| 文件项 | `is_ocr` | bool | `false` | 该文件是否 OCR |
| 文件项 | `page_ranges` | string | 可选 | 页码范围，如 `"2,4-6"` |

响应：

```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "batch_id": "e4488ea1-...",
    "file_urls": ["https://mineru.oss-cn-shanghai.aliyuncs.com/api-upload/...?...Signature=..."]
  }
}
```

### 2. 上传文件（PUT）

把文件字节 `PUT` 到 `file_urls[i]`（预签名地址原样使用，含 query 参数）。**不能携带 Content-Type / Content-MD5 头**，否则签名不匹配（实测 403 SignatureDoesNotMatch）。

### 3. 轮询结果

```
GET https://mineru.net/api/v4/extract-results/batch/{batch_id}
```

响应 `data.extract_result` 为数组，每个元素：

| 字段 | 说明 |
|------|------|
| `file_name` | 文件名 |
| `state` | `waiting-file` / `pending` / `running` / `done` / `failed` / `converting` |
| `full_zip_url` | 结果压缩包直链（`state=done` 时有效） |
| `err_msg` | 失败原因（`state=failed` 时有效） |
| `extract_progress.extracted_pages` / `total_pages` | 解析进度（`running` 时有效） |
| `data_id` | 提交时传入的自定义 ID |

### 4. 结果压缩包结构（实测）

解压 `full_zip_url` 后得到：

```
output/
├── full.md                         # 完整 Markdown（主文件，本脚本重命名为 <输入名>.md）
├── layout.json                     # 版面分析结果
├── <uuid>_content_list.json        # 结构化内容清单
├── <uuid>_content_list_v2.json     # 内容清单 v2
├── <uuid>_model.json               # 模型输出
├── <uuid>_origin.pdf               # 原始文件回传
└── images/                         # 提取的图片（无图片时不存在）
```

## 单文件 URL 解析（可选，输入为公开 URL 时用）

```
POST https://mineru.net/api/v4/extract/task
Content-Type: application/json
{ "url": "https://.../example.pdf", "model_version": "vlm" }
```

响应 `data.task_id`，再轮询 `GET /api/v4/extract/task/{task_id}`，字段同上（`state` / `full_zip_url` / `err_msg` / `extract_progress`）。

## 限制

- 单文件 ≤ 200MB，≤ 600 页。
- 支持格式：`.pdf` `.doc` `.docx` `.ppt` `.pptx` `.xls` `.xlsx`、图片（png/jpg/jpeg/jp2/webp/gif/bmp）、`.html`。
- `markdown` 与 `json` 为默认导出格式；`docx`/`html`/`latex` 需通过 `extra_formats` 指定。
- 注意：`file-urls/batch` 的请求体字段名是 `files`（不是 `file_names`），传错会返回 `code=-10002 type mismatch`。

## MinerU full.md 已知输出特性（实测，v1.1 后处理已针对性处理）

| 特性 | MinerU 行为 | 后处理 |
|------|-------------|--------|
| 表格 | 导出为 HTML `<table><tr><td>`，**非** Markdown 管道表 | 归一化为管道表 |
| 单元格竖线 | `|` 不转义（如绝对值 `\|x\|`），与列分隔符冲突 | 转义为 `\|` |
| 图片 | `![alt](images/xxx.jpg)` 相对链接 | 默认保留；`--obsidian` 转维基双链 `![[<dir>/images/xxx]]` |
| 公式 | `$$…$$` 块 + `$…$` 行内（合法 LaTeX/MathJax） | 只校验成对闭合，不重渲染 |
| 头部杂质 | 偶在顶部附加「研究论文」等来源/版式标注 | 清洗短首行杂质 |

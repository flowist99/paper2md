# paper2md

PDF / 论文 **高保真**转 Markdown —— 基于 [MinerU v4](https://mineru.net/api/v4) 精准解析 API，转换后自动做确定性后处理，最大程度保留公式、表格、图片与版面结构。

> 零第三方依赖，仅用 Python 标准库。既是一个可直接用的命令行工具，也是一个 WorkBuddy skill。

## 为什么不是又一个 pdf2md

市面上本地转换工具（marker / markitdown / pdf2md）很多，paper2md 的差异化在三点：

1. **云端 MinerU v4** —— 公式、表格、版面还原度高，尤其适合论文 / 研报 / 财报。
2. **确定性后处理（不靠模型）** —— 实测踩坑后固化：
   - HTML 表格 → Markdown 管道表（MinerU 默认导出裸 `<table>`，Obsidian 不渲染）
   - 单元格内 `|` 转义（绝对值 `|x|`、逻辑或等不再破坏列结构）
   - 图片按目的地生成 Obsidian 维基双链 `![[卡片目录/images/xxx]]` 或相对链接，并校验文件确实就位
   - 公式只验 `$$`/`$` 成对闭合（渲染交给 MathJax 查看器，不盲目重转）
   - 顶部来源/版式杂质自动清洗
3. **确认 + 清理流程** —— 转换完主动展示结果、请求确认，并按答复清理中间文件（落入废纸篓可恢复），交付的 `.md` 永不误删。

## 安装

```bash
git clone https://github.com/flowist99/paper2md.git
cd paper2md
```

## 配置 token

复制模板并填入你的 MinerU token（`Authorization: Bearer <token>`）：

```bash
cp config.example.json config.json
# 编辑 config.json，把 "YOUR_MINERU_TOKEN" 换成真实 token
```

token 解析顺序：`--token` 参数 → 环境变量 `MINERU_TOKEN` → `config.json`。

> ⚠️ 使用本工具需**自备 MinerU API token**，并遵守 [MinerU API 服务条款](https://mineru.net/apiManage/docs)（文件大小、页数、每日额度等限制）。paper2md 只是 MinerU 云端 API 的客户端，不托管也不分发 MinerU 源码。

## 用法

```bash
# 基本转换（输出到同目录 <文件名>_md/）
python3 scripts/paper2md.py --input 论文.pdf

# 指定输出目录 / 模型 / 语言
python3 scripts/paper2md.py --input 论文.pdf --output out_dir --model vlm --language ch

# 扫描件开启 OCR
python3 scripts/paper2md.py --input 扫描件.pdf --ocr

# 输出到 Obsidian vault（生成维基双链并校验图片）
python3 scripts/paper2md.py --input 论文.pdf --obsidian --card-dir "HARLA (ZH)"

# 转换完成后，清理中间文件（落入废纸篓，可恢复）
python3 scripts/paper2md.py --cleanup-only <输出目录>
python3 scripts/paper2md.py --cleanup-only <输出目录> --remove-images   # 连图片一起清
```

## 作为 WorkBuddy skill 使用

把本仓库放到 `~/.workbuddy/skills/paper2md/` 即可，触发词如「PDF 转 markdown」「解析这个 PDF」。详见 [`SKILL.md`](./SKILL.md)。

## 流程

```
file-urls/batch（带解析参数）→ PUT 上传 → extract-results/batch/{batch_id} 轮询
→ 下载 full_zip_url 解压 → 确定性后处理 → 输出 <文件名>.md
```

> 注意：MinerU v4 没有独立的"提交解析"步骤，`file-urls/batch` 本身即创建解析任务并返回 `batch_id`。

## 仓库结构

```
paper2md/
├── SKILL.md                     # skill 定义（触发词 / 输入输出 / 流程 / 经验规则）
├── scripts/paper2md.py          # 转换 + 后处理 + 清理（纯标准库）
├── references/mineru_api_v4.md  # 实测核验过的 MinerU v4 API 字段与坑
├── config.example.json          # token 模板（复制为 config.json 后填值）
└── README.md
```

## Topics

`pdf` · `markdown` · `mineru` · `obsidian` · `document-conversion` · `pdf-to-markdown`

## Acknowledgments

- 文档解析能力由 [MinerU](https://mineru.net)（OpenDataLab / MinerU Team）提供。paper2md 是其云端 API（`/api/v4`）的**独立客户端/集成**，**不包含 MinerU 源码**。
- MinerU 采用 MinerU Open Source License（基于 Apache 2.0）。若你将基于本工具构建的服务对外提供给第三方，请按 MinerU 许可要求，在产品界面或公开文档的显著位置标明使用了 MinerU。
- 详见 [`NOTICE`](./NOTICE)。

## License

Apache License 2.0 —— 详见 [LICENSE](./LICENSE)。  
Copyright 2026 flowist99.

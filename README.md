

# paper2md

> 📖 English version: [README_EN.md](./README_EN.md)

PDF / 论文 **高保真**转 Markdown —— 基于 [MinerU v4](https://mineru.net/api/v4) 精准解析 API，并在转换后做确定性后处理，**重点解决原模型在图片、表格、公式上的渲染缺陷**。

> 零第三方依赖，仅用 Python 标准库。既是一个可直接用的命令行工具，也是一个可加载到 Codex / WorkBuddy / Claude Code 的 skill。

## ⚠️ 使用前提（必读）：必须注册 MinerU 账户

**paper2md 不是离线工具，它是 MinerU 云端解析 API 的客户端。没有 MinerU 账户和 API token，本 skill 完全无法工作** —— 这是使用前提，请先完成注册再继续。

详细注册步骤：

1. **注册账户**：打开 [https://mineru.net](https://mineru.net)，点击注册，用邮箱或手机号完成账号注册并登录。
2. **获取 API Token**：登录后进入控制台 / 用户中心，找到 **API Key（Token）管理** 页面，创建一个 token（形如 `sk-xxxx…`）。这就是后续要用的 `Authorization: Bearer <token>`。
   - 入口参考：[MinerU API 管理台](https://mineru.net/apiManage/v4)
3. **妥善保管 token**：token 是你账户的凭证，请勿公开分享。paper2md 只在本地用它调用 API，不会上传到任何第三方。

> 注册后即可获得一定的免费解析额度；超出后按 MinerU 的计费策略付费。[MinerU API 服务条款](https://mineru.net/apiManage/docs)（文件大小、页数、每日额度等限制）请以官网当期为准。

---

## 核心特点：把图片、表格、公式真正处理好

论文 / 研报类文档最难的是**表格、公式、图片**三类元素。MinerU 的解析引擎很强，但它的 **Markdown 导出本身有几个反复出现的渲染缺陷**，导致"转出来了但看不了"。paper2md 用**确定性的后处理（代码，不靠模型）**逐一修复：

| 元素 | MinerU 原模型的缺陷（实测） | paper2md 的修复 |
|------|---------------------------|----------------|
| **表格** | 把表格导出为**裸 `<table>` HTML 标签**而非 Markdown 管道表。在 Obsidian 实时预览等查看器里**完全不渲染**，直接显示标签代码，观感就是"表格全部转换错误"；且单元格内的 `\|` 未转义（如 `\|x\|`），会与列分隔符冲突导致列数错乱、整行塌陷 | 确定性地把 `<table>` **解析为 Markdown 管道表**；构造管道表时**单元格内所有 `\|` 强制转义为 `\|`**，列结构不再被破坏 |
| **公式** | 公式本身是合法 MathJax（`$$` 块 + `$…$` 行内），但在**非 MathJax 查看器**（如部分预览面板）下不渲染，容易被误判为"转换损坏" | **只校验语法不重转**：`$$` 个数为偶数、行内 `$` 成对闭合即判定文件无误；输出时提示"公式需 MathJax 查看器（Obsidian 阅读视图）"，避免无效重转浪费额度 |
| **图片** | 默认 `![alt](images/xxx.jpg)` 相对链接，落到子目录卡片后路径/解析不稳，曾出现前缀被截断为裸文件名导致**图片不加载** | 按目的地决策：默认保留相对链接并**校验图片物理就位**；输出到 Obsidian 时用全路径维基双链 `![[卡片目录/images/xxx.jpg]]`（`--obsidian`），确保图片真正显示 |

此外还包含：

- **顶部杂质清洗**：MinerU 常在 markdown 头部附加"研究论文"等来源/版式标注，paper2md 自动清洗。
- **确认 + 清理流程**：转换完主动展示结果、请求确认，并按答复清理中间文件（`<文件名>.md` 永不误删，中间文件落入废纸篓可恢复）。

> 一句话：MinerU 负责"把复杂文档解析出来"，paper2md 负责"让解析结果在你常用的 Markdown 环境里**真正看得清、用得上**"。

---

## 支持的 AI 编程环境

paper2md 的核心是 `scripts/paper2md.py` —— 一个**纯 Python 标准库**的命令行工具，只要环境装有 Python 3 即可直接运行，因此天然兼容以下环境：

| 环境 | 用法 |
|------|------|
| **WorkBuddy** | 把本仓库放到 `~/.workbuddy/skills/paper2md/`，直接获得 SKILL.md 定义的触发词（「PDF 转 markdown」「解析这个 PDF」）与完整流程。 |
| **Claude Code** | 克隆本仓库后，可直接在终端运行 `python3 scripts/paper2md.py --input 论文.pdf`；也可把 `SKILL.md` 的内容作为 CLAUDE.md / 自定义指令交给 Claude Code，让它按既定流程调用脚本。 |
| **Codex** | 同样以纯 CLI 方式使用：在 Codex 的沙箱/终端里执行 `python3 scripts/paper2md.py`。需要联网访问 `mineru.net` 且已配置上述 MinerU token。 |

无论哪个环境，本质都是"配置 token → 跑脚本 → 拿回 `<文件名>.md` + 图片"，与具体 Agent 无关。

---

## 安装

```bash
git clone https://github.com/flowist99/paper2md.git
cd paper2md
```

## 配置 token

完成上面「使用前提」的注册后，复制模板并填入你的 MinerU token：

```bash
cp config.example.json config.json
# 编辑 config.json，把 "在此填入你的 MinerU Token（https://mineru.net 申请）" 换成真实 token（sk-xxxx）
```

token 解析顺序：`--token` 参数 → 环境变量 `MINERU_TOKEN` → `config.json`。

> ⚠️ 使用本工具需**自备 MinerU API token**（见上方「使用前提」），并遵守 [MinerU API 服务条款](https://mineru.net/apiManage/docs)（文件大小、页数、每日额度等限制）。paper2md 只是 MinerU 云端 API 的客户端，不托管也不分发 MinerU 源码。

## 用法

```bash
# 基本转换（输出到同目录 <文件名>_md/）
python3 scripts/paper2md.py --input 论文.pdf

# 指定输出目录 / 模型 / 语言
python3 scripts/paper2md.py --input 论文.pdf --output out_dir --model vlm --language ch

# 扫描件开启 OCR（arXiv 量化类论文若正文被 <sub> 切碎、符号缺失，加 --ocr 最干净）
python3 scripts/paper2md.py --input 扫描件.pdf --ocr

# 输出到 Obsidian vault（生成维基双链并校验图片）
python3 scripts/paper2md.py --input 论文.pdf --obsidian --card-dir "HARLA (ZH)"

# 转换完成后，清理中间文件（落入废纸篓，可恢复）
python3 scripts/paper2md.py --cleanup-only <输出目录>
python3 scripts/paper2md.py --cleanup-only <输出目录> --remove-images   # 连图片一起清
```

## 作为 skill 使用

- **WorkBuddy**：把本仓库放到 `~/.workbuddy/skills/paper2md/` 即可，触发词如「PDF 转 markdown」「解析这个 PDF」。详见 [`SKILL.md`](./SKILL.md)。
- **Claude Code / Codex**：见上方「支持的 AI 编程环境」，核心都是直接调用 `scripts/paper2md.py`。

## 流程

```
file-urls/batch（带解析参数）→ PUT 上传 → extract-results/batch/{batch_id} 轮询
→ 下载 full_zip_url 解压 → 确定性后处理（表格/公式/图片/杂质）→ 输出 <文件名>.md
```

> 注意：MinerU v4 没有独立的"提交解析"步骤，`file-urls/batch` 本身即创建解析任务并返回 `batch_id`。

## 仓库结构

```
paper2md/
├── SKILL.md                     # skill 定义（触发词 / 输入输出 / 流程 / 经验规则）
├── scripts/paper2md.py          # 转换 + 后处理 + 清理（纯标准库 CLI）
├── references/mineru_api_v4.md  # 实测核验过的 MinerU v4 API 字段与坑
├── config.example.json          # token 模板（复制为 config.json 后填值）
├── LICENSE                      # Apache 2.0
├── NOTICE                       # MinerU 致谢与标识义务
└── README.md
```

## Topics

`pdf` · `markdown` · `mineru` · `obsidian` · `document-conversion` · `pdf-to-markdown` · `formula` · `table`

## Acknowledgments

- 文档解析能力由 [MinerU](https://mineru.net)（OpenDataLab / MinerU Team）提供。paper2md 是其云端 API（`/api/v4`）的**独立客户端/集成**，**不包含 MinerU 源码**。
- MinerU 采用 MinerU Open Source License（基于 Apache 2.0）。若你将基于本工具构建的服务对外提供给第三方，请按 MinerU 许可要求，在产品界面或公开文档的显著位置标明使用了 MinerU。
- 详见 [`NOTICE`](./NOTICE)。

## License

Apache License 2.0 —— 详见 [LICENSE](./LICENSE)。  
Copyright 2026 flowist99.

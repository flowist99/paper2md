# paper2md

**High-fidelity** PDF / paper → Markdown conversion, powered by the [MinerU v4](https://mineru.net/api/v4) precision-extraction API, with a deterministic post-processing pass that **specifically fixes the source model's recurring rendering defects in images, tables, and formulas**.

> Zero third-party dependencies — Python standard library only. It works both as a ready-to-use command-line tool and as a skill loadable into Codex / WorkBuddy / Claude Code.

## ⚠️ Prerequisites (must read): you must register a MinerU account

**paper2md is not an offline tool — it is a client for MinerU's cloud parsing API. Without a MinerU account and API token, this skill is completely non-functional** — this is a hard prerequisite. Please complete registration before continuing.

Detailed registration steps:

1. **Create an account**: Open [https://mineru.net](https://mineru.net), click Sign Up, and register / log in with your email or phone number.
2. **Get an API token**: After logging in, go to the console / user center and find the **API Key (Token) management** page. Create a token (it looks like `sk-xxxx…`). This is the `Authorization: Bearer <token>` you will use later.
   - Entry reference: [MinerU API console](https://mineru.net/apiManage/v4)
3. **Keep your token safe**: The token is the credential for your account — do not share it publicly. paper2md only uses it locally to call the API and never uploads it to any third party.

> Registration grants a certain amount of free parsing quota; beyond that, MinerU's billing policy applies. Please refer to the official [MinerU API Terms](https://mineru.net/apiManage/docs) for current limits (file size, page count, daily quota, etc.).

---

## Core strengths: get images, tables, and formulas right

For papers / research reports, the hardest elements are **tables, formulas, and images**. MinerU's parsing engine is strong, but its **Markdown export itself has several recurring rendering defects**, leading to the "it converted but I can't see it" problem. paper2md fixes each one with a **deterministic post-processing pass (code, not a model)**:

| Element | MinerU's defect (observed in practice) | paper2md's fix |
|---------|----------------------------------------|----------------|
| **Tables** | Exports tables as **raw `<table>` HTML tags** instead of Markdown pipe tables. In viewers like Obsidian's live preview they **render as nothing** — the tag code is shown verbatim, so it looks like "every table is broken"; also, unescaped `\|` inside cells (e.g. `\|x\|`) collides with column separators, breaking column counts and collapsing whole rows | Deterministically **parses `<table>` into Markdown pipe tables**; when building pipe tables, **every in-cell `\|` is forced to `\|`**, so the column structure is never corrupted |
| **Formulas** | The formulas themselves are valid MathJax (`$$` blocks + `$…$` inline), but they don't render in **non-MathJax viewers** (some preview panes), which is easily mistaken for "corrupted conversion" | **Validate, don't re-convert**: an even count of `$$` and properly paired inline `$` means the file is fine; the output notes "formulas need a MathJax viewer (Obsidian reading view)", avoiding wasteful re-conversion that burns quota |
| **Images** | The default `![alt](images/xxx.jpg)` relative link is unstable once the file lands in a sub-directory card — the prefix was once truncated to a bare filename, causing **images not to load** | Decide by destination: keep the relative link by default and **verify the image physically exists**; when outputting to Obsidian, use full-path wiki links `![[card directory/images/xxx.jpg]]` (`--obsidian`) to guarantee images actually display |

Also included:

- **Header impurity cleaning**: MinerU often appends source / layout annotations like "Research Paper" at the top of the markdown; paper2md cleans these automatically.
- **Confirm + cleanup flow**: After conversion, it proactively shows the result and asks for confirmation, then cleans up intermediate files based on your reply (the `<filename>.md` is never deleted by mistake; intermediate files go to the trash and are recoverable).

> In one line: MinerU "parses the complex document out", and paper2md makes sure those results are **actually legible and usable in the Markdown environment you use every day**.

---

## Supported AI coding environments

The core of paper2md is `scripts/paper2md.py` — a **pure Python standard-library** command-line tool that runs directly in any environment with Python 3, so it is natively compatible with the following:

| Environment | Usage |
|-------------|-------|
| **WorkBuddy** | Place this repo at `~/.workbuddy/skills/paper2md/` to get the trigger words defined in SKILL.md ("PDF to markdown", "parse this PDF") and the full flow. |
| **Claude Code** | After cloning this repo, run `python3 scripts/paper2md.py --input paper.pdf` directly in the terminal; you can also hand the content of `SKILL.md` to Claude Code as CLAUDE.md / custom instructions so it calls the script following the established flow. |
| **Codex** | Same pure-CLI usage: run `python3 scripts/paper2md.py` in Codex's sandbox / terminal. It needs network access to `mineru.net` and a configured MinerU token as described above. |

Regardless of environment, the essence is always "configure token → run script → get back `<filename>.md` + images", independent of the specific agent.

---

## Install

```bash
git clone https://github.com/flowist99/paper2md.git
cd paper2md
```

## Configure token

After completing registration in the "Prerequisites" section above, copy the template and fill in your MinerU token:

```bash
cp config.example.json config.json
# Edit config.json, replacing "YOUR_MINERU_TOKEN" with your real token (sk-xxxx)
```

Token resolution order: `--token` argument → `MINERU_TOKEN` environment variable → `config.json`.

> ⚠️ Using this tool requires **your own MinerU API token** (see "Prerequisites" above) and compliance with the [MinerU API Terms](https://mineru.net/apiManage/docs) (file size, page count, daily quota, etc.). paper2md is only a client for MinerU's cloud API — it does not host or distribute MinerU source code.

## Usage

```bash
# Basic conversion (outputs to <filename>_md/ in the same directory)
python3 scripts/paper2md.py --input paper.pdf

# Specify output directory / model / language
python3 scripts/paper2md.py --input paper.pdf --output out_dir --model vlm --language ch

# Enable OCR for scanned docs (arXiv quant papers whose text gets shredded by <sub> / missing symbols are cleanest with --ocr)
python3 scripts/paper2md.py --input scan.pdf --ocr

# Output to an Obsidian vault (generate wiki links and verify images)
python3 scripts/paper2md.py --input paper.pdf --obsidian --card-dir "HARLA (ZH)"

# After conversion, clean up intermediate files (sent to trash, recoverable)
python3 scripts/paper2md.py --cleanup-only <output_dir>
python3 scripts/paper2md.py --cleanup-only <output_dir> --remove-images   # also remove images
```

## Use as a skill

- **WorkBuddy**: Place this repo at `~/.workbuddy/skills/paper2md/`; trigger words include "PDF to markdown" and "parse this PDF". See [`SKILL.md`](./SKILL.md).
- **Claude Code / Codex**: See "Supported AI coding environments" above — both are essentially about calling `scripts/paper2md.py` directly.

## Pipeline

```
file-urls/batch (with parsing params) → PUT upload → extract-results/batch/{batch_id} polling
→ download full_zip_url and unzip → deterministic post-processing (tables / formulas / images / impurities) → output <filename>.md
```

> Note: MinerU v4 has no separate "submit parsing" step — `file-urls/batch` itself creates the parsing task and returns the `batch_id`.

## Repository structure

```
paper2md/
├── SKILL.md                     # skill definition (triggers / I/O / pipeline / lessons)
├── scripts/paper2md.py          # convert + post-process + cleanup (pure stdlib CLI)
├── references/mineru_api_v4.md  # verified MinerU v4 API fields and pitfalls
├── config.example.json          # token template (copy to config.json then fill in)
├── LICENSE                      # Apache 2.0
├── NOTICE                       # MinerU attribution / marking obligations
└── README.md                    # Chinese version
└── README_EN.md                 # English version
```

## Topics

`pdf` · `markdown` · `mineru` · `obsidian` · `document-conversion` · `pdf-to-markdown` · `formula` · `table`

## Acknowledgments

- Document parsing is provided by [MinerU](https://mineru.net) (OpenDataLab / MinerU Team). paper2md is an **independent client / integration** of its cloud API (`/api/v4`) and **does not include MinerU source code**.
- MinerU is released under the MinerU Open Source License (based on Apache 2.0). If you build a service on top of this tool and offer it to third parties, please mark the use of MinerU prominently in your product UI or public documentation, as required by the MinerU license.
- See [`NOTICE`](./NOTICE) for details.

## License

Apache License 2.0 — see [LICENSE](./LICENSE).  
Copyright 2026 flowist99.

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF 高保真转 Markdown —— 基于 MinerU v4 精准解析 API（v1.2）。

将本地 PDF（也支持 doc/docx/ppt/pptx/xls/xlsx、图片、html）转换为 Markdown，
最大程度保留公式（LaTeX）、表格、图片与版面结构。

流程（与官方 SDK 一致，无独立提交步骤）：
    1. POST /api/v4/file-urls/batch —— 携带解析参数，返回 batch_id 与预签名上传地址
    2. PUT 文件原始字节到预签名地址
    3. GET /api/v4/extract-results/batch/{batch_id} —— 轮询至 done/failed
    4. 下载 full_zip_url 并解压
    5. 转换后处理：HTML 表格→管道表、单元格 | 转义、图片链接处理、公式校验、顶部杂质清洗
    6. 输出「交付文件」与「可清理中间文件」清单，供调用方（Agent）请求用户确认后清理

仅使用 Python 标准库，无需安装第三方依赖。

用法示例：
    python3 paper2md.py --input 论文.pdf
    python3 paper2md.py --input 论文.pdf --output out_dir
    python3 paper2md.py --input a.pdf --model pipeline --language en
    python3 paper2md.py --input 扫描件.pdf --ocr
    python3 paper2md.py --input 论文.pdf --obsidian --card-dir "HARLA (ZH)"
    # 用户确认后清理中间文件（移入废纸篓，可恢复）
    python3 paper2md.py --cleanup-only out_dir [--remove-images]
"""
import argparse
import http.client
import html as html_lib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

API_BASE = "https://mineru.net/api/v4"
SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = SKILL_DIR / "config.json"

SUPPORTED_EXT = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
                 ".png", ".jpg", ".jpeg", ".jp2", ".webp", ".gif", ".bmp", ".html"}
MAX_FILE_SIZE = 200 * 1024 * 1024  # 200 MB

# 顶部杂质关键词（MinerU 偶在 full.md 头部附加来源/版式标注）
DEFAULT_IMPURITY = ["研究论文", "研究报告", "研究報告", "research paper", "research report"]


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Token 与 HTTP 基础
# ---------------------------------------------------------------------------

def load_config():
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def resolve_token(arg):
    """Token 解析优先级：--token 参数 > MINERU_TOKEN 环境变量 > config.json。"""
    if arg:
        return arg
    env = os.environ.get("MINERU_TOKEN")
    if env:
        return env
    cfg = load_config()
    if cfg.get("token"):
        return cfg["token"]
    sys.exit("错误：未找到 MinerU Token。请用 --token 传入，或设置环境变量 MINERU_TOKEN，"
             "或写入 %s 的 token 字段。" % CONFIG_PATH)


def api_call(method, url, token, json_body=None, timeout=120):
    """调用 MinerU API 接口（带 Bearer 鉴权），返回 (status, bytes)。"""
    req = urllib.request.Request(
        url, method=method,
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    if json_body is not None:
        req.data = json.dumps(json_body).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def put_bytes(url, data, timeout=600):
    """把原始字节 PUT 到预签名上传地址。

    预签名 URL 按「无 Content-Type / 无 Content-MD5」签名，urllib 会自动补 Content-Type
    导致 OSS 报 SignatureDoesNotMatch，故用 http.client 精确控制请求头（不携带 Content-Type）。
    """
    parts = urlsplit(url)
    conn = http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout)
    try:
        path = parts.path + ("?" + parts.query if parts.query else "")
        conn.request("PUT", path, body=data)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# MinerU API 主流程
# ---------------------------------------------------------------------------

def request_upload(path, args, token):
    """请求上传地址并同时创建解析任务，返回 (batch_id, file_url, name)。

    注意：解析参数（model/language/table/formula/ocr）都在这一步传入，
    该接口返回的 batch_id 即解析任务的 batch_id，无需再单独提交。
    """
    name = Path(path).name
    file_item = {"name": name}
    if args.data_id:
        file_item["data_id"] = args.data_id
    if args.ocr:
        file_item["is_ocr"] = True
    if args.page_ranges:
        file_item["page_ranges"] = args.page_ranges

    body = {
        "files": [file_item],
        "model_version": args.model,
        "language": args.language,
        "enable_table": args.table,
        "enable_formula": args.formula,
    }
    if args.extra_formats:
        body["extra_formats"] = args.extra_formats

    log("[1/4] 获取上传地址并创建解析任务 (model=%s, ocr=%s, formula=%s, table=%s) ..."
        % (args.model, args.ocr, args.formula, args.table))
    status, raw = api_call("POST", API_BASE + "/file-urls/batch", token, json_body=body)
    if status != 200:
        sys.exit("获取上传地址失败 HTTP %s: %s" % (status, raw.decode(errors="replace")[:500]))
    j = json.loads(raw)
    if j.get("code") != 0:
        sys.exit("获取上传地址失败: %s" % j)
    batch_id = j["data"].get("batch_id")
    file_urls = j["data"].get("file_urls") or []
    if not batch_id or not file_urls:
        sys.exit("响应缺少 batch_id/file_urls: %s" % j)
    return batch_id, file_urls[0], name


def upload_file(file_url, path, name):
    log("[2/4] 上传文件 %s ..." % name)
    status, raw = put_bytes(file_url, Path(path).read_bytes())
    if status not in (200, 201, 204):
        sys.exit("上传文件失败 HTTP %s: %s" % (status, raw.decode(errors="replace")[:500]))
    log("      上传完成")


def poll_result(batch_id, token, interval, max_wait):
    """轮询批量结果，直到 state 为 done 或 failed，返回单条结果 dict。"""
    url = API_BASE + "/extract-results/batch/" + batch_id
    start = time.time()
    while True:
        status, raw = api_call("GET", url, token)
        if status == 200:
            j = json.loads(raw)
            if j.get("code") == 0:
                results = j["data"].get("extract_result") or []
                if results:
                    r = results[0]
                    state = r.get("state")
                    if state in ("done", "failed"):
                        return r
                    prog = r.get("extract_progress") or {}
                    done_pages = prog.get("extracted_pages", 0)
                    total = prog.get("total_pages", 0)
                    if total:
                        log("      状态=%s  %s/%s 页" % (state, done_pages, total))
                    else:
                        log("      状态=%s" % state)
                else:
                    log("      尚未返回结果，继续等待 ...")
            else:
                log("      查询返回 code=%s msg=%s" % (j.get("code"), j.get("msg")))
        else:
            log("      查询状态异常 HTTP %s，稍后重试 ..." % status)
        if time.time() - start > max_wait:
            sys.exit("等待超时（%s 秒）。可稍后用 batch_id=%s 再次查询。" % (max_wait, batch_id))
        time.sleep(interval)


def download_and_extract(zip_url, out_dir, token):
    """下载解析结果 zip 并解压，返回 full.md 路径。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log("[3/4] 下载并解压解析结果 ...")
    try:
        req = urllib.request.Request(zip_url, headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
    except urllib.error.HTTPError:
        with urllib.request.urlopen(zip_url, timeout=300) as r:
            data = r.read()
    zip_path = out_dir / "_result.zip"
    zip_path.write_bytes(data)

    with zipfile.ZipFile(zip_path) as z:
        z.extractall(out_dir)
    zip_path.unlink()
    return out_dir / "full.md"


# ---------------------------------------------------------------------------
# 转换后处理（v1.1）
# ---------------------------------------------------------------------------

def _cell_to_text(cell_html):
    """把一个 <td>/<th> 的 HTML 片段转成纯文本单元格。"""
    s = re.sub(r'<br\s*/?>', ' ', cell_html, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    s = html_lib.unescape(s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def _escape_pipe(s):
    """单元格内 | 转义为 \\|，避免与列分隔符冲突（如绝对值 |x|）。"""
    return s.replace('|', '\\|')


def _html_table_to_pipe(block):
    """把单个 <table>…</table> 块转成 Markdown 管道表，返回字符串。"""
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', block, re.S | re.I)
    parsed = [[_escape_pipe(_cell_to_text(c))
               for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', tr, re.S | re.I)]
              for tr in rows]
    parsed = [r for r in parsed if r]
    if not parsed:
        return block  # 无单元格，保持原样
    ncol = max(len(r) for r in parsed)
    lines = []
    for i, row in enumerate(parsed):
        cells = (row + [''] * ncol)[:ncol]
        lines.append('| ' + ' | '.join(cells) + ' |')
        if i == 0:
            lines.append('| ' + ' | '.join(['---'] * ncol) + ' |')
    return '\n'.join(lines)


def html_tables_to_pipe(md):
    """把全文所有 <table>…</table> 转成 Markdown 管道表，返回 (md, 转换数量)。"""
    pattern = re.compile(r'<table[^>]*>.*?</table>', re.S | re.I)
    count = [0]

    def repl(m):
        count[0] += 1
        return _html_table_to_pipe(m.group(0))

    return pattern.sub(repl, md), count[0]


def process_images(md, out_dir, obsidian, card_dir):
    """处理图片引用：可选转为 Obsidian 维基双链，并校验引用文件是否存在。"""
    img_dir = Path(out_dir) / "images"
    if obsidian:
        base = (card_dir.rstrip('/') + '/') if card_dir else ''

        def repl(m):
            target = m.group(2)
            if target.startswith(('http://', 'https://', '/', 'data:')):
                return m.group(0)
            return '![[%s%s]]' % (base, target)

        md = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)\)', repl, md)
        refs = re.findall(r'!\[\[([^\]]+)\]\]', md)
    else:
        refs = re.findall(r'!\[[^\]]*\]\(([^)\s]+)\)', md)

    present = set(p.name for p in img_dir.iterdir()) if img_dir.exists() else set()
    local = [r for r in refs if not r.startswith(('http://', 'https://', '/', 'data:'))]
    missing = []
    for ref in local:
        fname = ref.rsplit('/', 1)[-1]
        if fname and fname not in present:
            missing.append(fname)

    if missing:
        report = "图片引用 %d 个，⚠️ 缺失 %d 个：%s" % (len(local), len(missing), ", ".join(missing[:5]))
    elif local:
        report = "图片引用 %d 个，均已就位" % len(local)
    else:
        report = "无图片引用"
    return md, report


def validate_formula(md):
    """公式语法校验：只验 $$ / $ 是否成对闭合，不验渲染（渲染是查看器职责）。"""
    dd = md.count('$$')
    single = md.count('$') - 2 * dd
    msgs = ["公式块 $$: %d" % dd]
    if dd % 2 != 0:
        msgs.append("⚠️ $$ 数量为奇数（可能缺闭合）")
    if single % 2 != 0:
        msgs.append("⚠️ 行内 $ 数量 %d 为奇数（可能缺闭合）" % single)
    elif single:
        msgs.append("行内 $: %d" % single)
    return "公式校验: " + "；".join(msgs)


def clean_head(md, keywords):
    """清理顶部杂质：去掉首尾空行，并去掉匹配杂质关键词的短首行。"""
    lines = md.split('\n')
    while lines and not lines[0].strip():
        lines.pop(0)
    removed = []
    if lines and keywords:
        first = lines[0].strip()
        if len(first) <= 24 and any(k in first.lower() for k in keywords):
            removed.append(first)
            lines.pop(0)
            while lines and not lines[0].strip():
                lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return '\n'.join(lines), removed


def postprocess(md_text, out_dir, args):
    """转换后处理流水线，返回 (md_text, reports 列表)。"""
    reports = []

    if args.impurity_keywords is None:
        keywords = list(DEFAULT_IMPURITY)
    else:
        keywords = [k.strip() for k in args.impurity_keywords.split(',') if k.strip()]
    md_text, removed = clean_head(md_text, keywords)
    if removed:
        reports.append("清理顶部杂质: %s" % "、".join(removed))

    md_text, n = html_tables_to_pipe(md_text)
    if n:
        reports.append("HTML 表格 → Markdown 管道表: %d 个" % n)

    md_text, img_report = process_images(md_text, out_dir, args.obsidian, args.card_dir)
    reports.append(img_report)

    reports.append(validate_formula(md_text))
    return md_text, reports


# ---------------------------------------------------------------------------
# 中间文件清理（v1.2）
# ---------------------------------------------------------------------------

def _trash(path):
    """把文件/目录移入废纸篓（macOS ~/.Trash），避免不可逆删除。"""
    path = Path(path)
    if not path.exists():
        return None
    trash = Path.home() / ".Trash"
    try:
        trash.mkdir(exist_ok=True)
    except OSError:
        trash = path.parent / ".trash"
        trash.mkdir(exist_ok=True)
    target = trash / path.name
    if target.exists():
        target = trash / (path.stem + "_" + time.strftime("%Y%m%d_%H%M%S") + path.suffix)
    shutil.move(str(path), str(target))
    return target


def list_cleanable(out_dir):
    """列出可清理的中间文件（不含交付文件 <文件名>.md 与 images/）。"""
    out_dir = Path(out_dir)
    cleanable = []
    if not out_dir.is_dir():
        return cleanable
    for p in sorted(out_dir.iterdir()):
        n = p.name.lower()
        if p.is_file() and (n == "layout.json"
                            or n.endswith("_content_list.json")
                            or n.endswith("_content_list_v2.json")
                            or n.endswith("_model.json")
                            or n.endswith("_origin.pdf")):
            cleanable.append(p)
    return cleanable


def cleanup_and_report(out_dir, remove_images):
    """把中间文件（及可选 images/）移入废纸篓，并打印处理结果。"""
    out_dir = Path(out_dir).expanduser()
    if not out_dir.is_dir():
        sys.exit("目录不存在: %s" % out_dir)
    targets = list_cleanable(out_dir)
    img = out_dir / "images"
    if remove_images and img.exists():
        targets.append(img)
    if not targets:
        print("无可清理的中间文件，交付文件已保留。")
        return
    print("将移入废纸篓（可恢复）:")
    for t in targets:
        print("  - %s" % t)
    removed = []
    for t in targets:
        dest = _trash(t)
        if dest:
            removed.append(dest)
    print("已清理 %d 项，均移入废纸篓（~/.Trash），可随时恢复。" % len(removed))
    keep = [p for p in sorted(out_dir.iterdir())]
    if keep:
        print("保留文件:")
        for p in keep:
            print("  - %s" % p)
    else:
        print("输出目录已清空。")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="PDF 高保真转 Markdown（MinerU v4, v1.2）")
    ap.add_argument("--input", "-i", help="输入文件路径（PDF 等）")
    ap.add_argument("--output", "-o", help="输出目录（默认与输入同目录下的 <文件名>_md）")
    ap.add_argument("--token", help="MinerU Token（缺省读 MINERU_TOKEN 环境变量 / config.json）")
    ap.add_argument("--model", default="vlm", choices=["pipeline", "vlm", "MinerU-HTML"],
                    help="模型版本：vlm(高保真,默认) / pipeline(更快) / MinerU-HTML(html 源)")
    ap.add_argument("--language", default="ch", help="文档语言，默认 ch，英文文档用 en")
    ap.add_argument("--ocr", action="store_true", help="开启 OCR（扫描版 PDF 建议开启）")
    ap.add_argument("--formula", type=lambda s: s.lower() in ("1", "true", "yes"),
                    default=True, help="是否识别公式，默认 true")
    ap.add_argument("--table", type=lambda s: s.lower() in ("1", "true", "yes"),
                    default=True, help="是否识别表格，默认 true")
    ap.add_argument("--extra-formats", help="额外导出格式，逗号分隔：docx,html,latex")
    ap.add_argument("--data-id", help="自定义数据 ID")
    ap.add_argument("--page-ranges", help="页码范围，如 2,4-6")
    ap.add_argument("--poll-interval", type=int, default=3, help="轮询间隔秒数，默认 3")
    ap.add_argument("--max-wait", type=int, default=3600, help="最长等待秒数，默认 3600")
    # v1.1 后处理参数
    ap.add_argument("--obsidian", action="store_true",
                    help="图片链接转为 Obsidian 维基双链 ![[<目录>/images/xxx]]")
    ap.add_argument("--card-dir", default=None,
                    help="Obsidian vault 内卡片目录名（默认取输出目录名），如 'HARLA (ZH)'")
    ap.add_argument("--impurity-keywords", default=None,
                    help="顶部杂质关键词，逗号分隔；传空字符串则关闭清洗")
    # v1.2 清理参数
    ap.add_argument("--cleanup-only", metavar="DIR", default=None,
                    help="只清理指定输出目录的中间文件（不转换），需用户确认后使用")
    ap.add_argument("--remove-images", action="store_true",
                    help="连同 images/ 目录一起清理（仅与 --cleanup-only 连用；注意会破坏 MD 图片显示）")
    args = ap.parse_args()

    if args.cleanup_only:
        cleanup_and_report(args.cleanup_only, args.remove_images)
        return

    if not args.input:
        sys.exit("需要 --input 指定输入文件，或 --cleanup-only 指定要清理的输出目录")

    src = Path(args.input).expanduser()
    if not src.exists():
        sys.exit("输入文件不存在: %s" % src)
    ext = src.suffix.lower()
    if ext not in SUPPORTED_EXT:
        sys.exit("不支持的文件类型: %s（支持 %s）" % (ext, ", ".join(sorted(SUPPORTED_EXT))))
    if src.stat().st_size > MAX_FILE_SIZE:
        sys.exit("文件超过 200MB 限制")

    token = resolve_token(args.token)
    stem = src.stem
    out_dir = Path(args.output).expanduser() if args.output else src.parent / (stem + "_md")
    if args.card_dir is None:
        args.card_dir = out_dir.name

    batch_id, file_url, name = request_upload(src, args, token)
    log("      任务 batch_id = %s" % batch_id)
    upload_file(file_url, src, name)

    result = poll_result(batch_id, token, args.poll_interval, args.max_wait)
    state = result.get("state")
    if state == "failed":
        sys.exit("解析失败: %s" % result.get("err_msg"))
    zip_url = result.get("full_zip_url")
    if not zip_url:
        sys.exit("结果中缺少 full_zip_url: %s" % result)

    full_md = download_and_extract(zip_url, out_dir, token)
    if not full_md.exists():
        sys.exit("解析结果中未找到 full.md: %s" % out_dir)

    log("[4/4] 转换后处理 ...")
    md_text = full_md.read_text(encoding="utf-8")
    md_text, reports = postprocess(md_text, out_dir, args)
    final_md = out_dir / (stem + ".md")
    final_md.write_text(md_text, encoding="utf-8")
    full_md.unlink()

    print("转换完成")
    print("  Markdown: %s" % final_md)
    print("  输出目录: %s" % out_dir)
    for r in reports:
        print("  - %s" % r)
    img = out_dir / "images"
    if img.exists():
        print("  图片目录: %s" % img)
    cleanable = list_cleanable(out_dir)
    if cleanable:
        print("  中间文件: %d 项可清理（layout.json / *_content_list*.json / *_model.json / *_origin.pdf）" % len(cleanable))
        print("  清理命令: python3 %s --cleanup-only %s" % (__file__, out_dir))
        if img.exists():
            print("  如需连图片一起清理，加 --remove-images（会破坏 MD 中的图片显示）")
    if args.obsidian:
        print("  注意: 公式需 MathJax 查看器（Obsidian 阅读视图）才渲染，文件本身无需重转。")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""ipynb2pdf —— 把 Jupyter notebook 转成排版良好的 A4 PDF。

用法:
    python ipynb2pdf.py notebook.ipynb [更多.ipynb ...]
    python ipynb2pdf.py 第2章.ipynb -o 输出目录 --no-code

依赖（首次运行自动下载到本地缓存，无需手动安装）：
    markdown-it-py / mdurl  —— CommonMark 解析（列表、表格行为与 Jupyter 一致）
    pygments                —— 代码高亮
    pymupdf                 —— 页码与水印（缺失时自动跳过页码）
    MathJax tex-svg.js      —— 公式转矢量
    以及系统上的 Microsoft Edge / Google Chrome 之一（无头打印引擎）
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

VERSION = "1.0"
IS_WIN = os.name == "nt"

# ---------------------------------------------------------------- 依赖自举 ----

def vendor_dir() -> str:
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "ipynb2pdf", "vendor")


def _download(url: str, timeout: int = 120) -> bytes:
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ipynb2pdf/%s" % VERSION})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as exc:  # 网络抖动/镜像抽风：退避重试
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("下载失败 %s: %s" % (url, last))


def _pypi_wheel(pkg: str, prefer: str | None = None) -> str:
    info = json.loads(_download("https://pypi.org/pypi/%s/json" % pkg, 60).decode("utf-8"))
    files = [f for f in info["urls"] if f["filename"].endswith(".whl")]
    if prefer:
        for f in files:
            if prefer in f["filename"]:
                return f["url"]
    for f in files:
        if f["filename"].endswith("-py3-none-any.whl"):
            return f["url"]
    if not files:
        raise RuntimeError("no wheel for %s" % pkg)
    return files[0]["url"]


def _install_wheel(pkg: str, prefer: str | None = None) -> None:
    dest = vendor_dir()
    os.makedirs(dest, exist_ok=True)
    url = _pypi_wheel(pkg, prefer)
    print("   下载 %s" % url.rsplit("/", 1)[-1])
    with zipfile.ZipFile(io.BytesIO(_download(url, 300))) as z:
        z.extractall(dest)


MATHJAX_URLS = [
    "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-svg.js",
    "https://unpkg.com/mathjax@3.2.2/es5/tex-svg.js",
    "https://cdnjs.cloudflare.com/ajax/libs/mathjax/3.2.2/es5/tex-svg.js",
]


def ensure_deps(quiet: bool = False) -> dict:
    """确保 markdown-it / pygments / pymupdf / tex-svg.js 可用，返回资源路径。"""
    vendor = vendor_dir()
    if vendor not in sys.path:
        sys.path.insert(0, vendor)

    def say(msg):
        if not quiet:
            print(msg)

    try:
        import markdown_it  # noqa: F401
    except ImportError:
        say("   首次运行：下载 markdown-it-py ...")
        _install_wheel("markdown-it-py")
        _install_wheel("mdurl")

    try:
        import pygments  # noqa: F401
    except ImportError:
        say("   首次运行：下载 pygments ...")
        _install_wheel("pygments")

    try:
        import pymupdf  # noqa: F401
    except ImportError:
        say("   首次运行：下载 pymupdf ...")
        try:
            _install_wheel("pymupdf", prefer="abi3-win_amd64" if IS_WIN else "")
        except Exception as exc:  # 页码只是锦上添花
            say("   (pymupdf 安装失败，将跳过页码：%s)" % exc)

    mj = os.path.join(vendor, "tex-svg.js")
    if not os.path.exists(mj) or os.path.getsize(mj) < 100_000:
        last = None
        for url in MATHJAX_URLS:
            try:
                say("   首次运行：下载 MathJax (%s) ..." % url.split("/")[2])
                data = _download(url, 300)
                with open(mj, "wb") as f:
                    f.write(data)
                break
            except Exception as exc:
                last = exc
        else:
            raise SystemExit("无法下载 MathJax：%s" % last)
    return {"vendor": vendor, "mathjax": mj}


# -------------------------------------------------------------- HTML 生成 ----

CSS_TEMPLATE = r"""
@page { size: %(paper)s; margin: %(margin)s; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body {
  margin: 0;
  font-family: "Times New Roman", "SimSun", "Songti SC", "Noto Serif CJK SC", "Microsoft YaHei", serif;
  font-size: 10.4pt;
  line-height: 1.62;
  color: #111;
  text-align: left;
  orphans: 3; widows: 3;
}
.doc-title {
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  font-size: 18.5pt; font-weight: 700; line-height: 1.35;
  text-align: center; margin: 0 0 4pt 0;
}
.doc-rule {
  border: 0; border-top: 2.2pt solid #1a3e6e; border-bottom: 0.6pt solid #1a3e6e;
  height: 1.6pt; margin: 6pt 0 14pt 0;
}
h1 { font-size: 16pt; text-align: center; margin: 0 0 4pt; }
h2, h3, h4, h5 {
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  color: #12365f; line-height: 1.35; margin: 15pt 0 5pt;
  page-break-after: avoid; break-after: avoid;
}
h2 { font-size: 13.5pt; }
h3 { font-size: 11.8pt; }
h4 { font-size: 10.8pt; color: #23507f; margin-top: 11pt; }
h5 { font-size: 10.4pt; }
p { margin: 4pt 0; }
blockquote {
  margin: 6pt 0; padding: 4pt 8pt;
  border-left: 2.4pt solid #9fb4cc; background: #f5f8fc;
  color: #24384f; font-size: 9.9pt;
}
ul, ol { margin: 4pt 0; padding-left: 20pt; }
li { margin: 1.6pt 0; }
li > p { margin: 1pt 0; }
code {
  font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: 0.9em; background: #eef2f6; padding: 0 2pt; border-radius: 2pt;
}
table {
  border-collapse: collapse; margin: 7pt auto; font-size: 9.6pt;
  page-break-inside: avoid; break-inside: avoid;
}
th, td { border: 0.6pt solid #6d7f93; padding: 2.2pt 5pt; text-align: center; }
th { background: #e7eef6; font-weight: 700; }
.cell-code { margin: 7pt 0 3pt; }
.cell-out { margin: 0 0 8pt; }
div.highlight {
  background: #f7f8fa; border: 0.5pt solid #d2d9e2; border-left: 2.6pt solid #3c6ea5;
  border-radius: 1pt; padding: 3.5pt 6pt; margin: 3pt 0;
  page-break-inside: avoid; break-inside: avoid;
}
div.highlight pre, pre.stream, pre.plain {
  margin: 0;
  font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: 8.1pt; line-height: 1.44;
  white-space: pre-wrap; word-break: break-word;
}
pre.stream, pre.plain {
  background: #fbfbfc; border: 0.5pt dashed #c9d2dc; border-radius: 1pt;
  padding: 3pt 6pt; margin: 3pt 0; color: #24303c;
  page-break-inside: avoid; break-inside: avoid;
}
img.plot {
  display: block; max-width: 100%%; margin: 5pt auto 3pt;
  page-break-inside: avoid; break-inside: avoid;
}
.math-display {
  display: block; margin: 6pt 0; text-align: center;
  page-break-inside: avoid; break-inside: avoid;
}
.math-inline { white-space: nowrap; }
mjx-container[display="true"] { margin: 4pt 0 !important; }
mjx-container[jax="SVG"] { font-size: 95%%; }
"""

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>%(title)s</title>
<script>
window.MathJax = {
  tex: {
    inlineMath: [['\\\\(', '\\\\)']],
    displayMath: [['\\\\[', '\\\\]']],
    processEscapes: true,
    tags: 'none'
  },
  svg: { fontCache: 'local', scale: 1.0 },
  options: { enableMenu: false, enableAssistiveMml: false },
  startup: {
    typeset: true,
    ready: function () {
      MathJax.startup.defaultReady();
      MathJax.startup.promise.then(function () { document.body.dataset.mathjax = 'done'; });
    }
  }
};
</script>
<script src="tex-svg.js"></script>
<style>%(css)s\n%(pygments)s</style>
</head>
<body>
%(body)s
</body>
</html>
"""

# nbconvert 的 `basic` 模板只输出正文片段，且 markdown 里的公式保留 $…$ 原样，
# 所以包一层外壳：本项目的打印 CSS + 直接吃 $ 定界符的 MathJax v3 配置。
NBCONVERT_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>%(title)s</title>
<script>
window.MathJax = {
  tex: {
    inlineMath: [['$', '$'], ['\\\\(', '\\\\)']],
    displayMath: [['$$', '$$'], ['\\\\[', '\\\\]']],
    processEscapes: true,
    tags: 'none',
    macros: {
      xleftrightarrow: ["\\\\overset{#1}{\\\\longleftrightarrow}", 1],
      xrightarrow: ["\\\\overset{#1}{\\\\longrightarrow}", 1],
      xleftarrow: ["\\\\overset{#1}{\\\\longleftarrow}", 1]
    }
  },
  svg: { fontCache: 'local', scale: 1.0 },
  options: { enableMenu: false, enableAssistiveMml: false },
  startup: {
    typeset: true,
    ready: function () {
      MathJax.startup.defaultReady();
      MathJax.startup.promise.then(function () { document.body.dataset.mathjax = 'done'; });
    }
  }
};
</script>
<script src="tex-svg.js"></script>
<style>%(css)s\n%(extra)s</style>
</head>
<body>
%(body)s
</body>
</html>
"""

# 适配 nbconvert basic 片段的类名（.cell / .input_area / .output_png …）
NBCONVERT_CSS = r"""
.cell { margin: 0 0 7pt; }
.prompt { display: none; }
.anchor-link { display: none; }
.text_cell_render h1 { font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  font-size: 17pt; text-align: center; line-height: 1.4; margin: 0 0 10pt; }
.input_area { margin: 4pt 0 2pt; }
div.highlight { background: #f7f8fa; border: 0.5pt solid #d2d9e2; border-left: 2.6pt solid #3c6ea5;
  border-radius: 1pt; padding: 3.5pt 6pt; margin: 3pt 0; page-break-inside: avoid; break-inside: avoid; }
div.highlight pre { margin: 0; font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: 8.1pt; line-height: 1.44; white-space: pre-wrap; word-break: break-word; }
.output_area { margin: 3pt 0; }
.output_text pre, .output_stream pre { font-family: "Cascadia Mono", Consolas, monospace;
  font-size: 8.1pt; background: #fbfbfc; border: 0.5pt dashed #c9d2dc; padding: 3pt 6pt;
  white-space: pre-wrap; break-inside: avoid; }
.output_png img, .output_jpeg img, .output_svg svg {
  display: block; max-width: 100%; margin: 5pt auto 3pt;
  page-break-inside: avoid; break-inside: avoid; }
.text_cell_render > :first-child { margin-top: 0; }
.text_cell_render table { margin: 7pt auto; }
"""


class NotebookRenderer:
    def __init__(self, opts: argparse.Namespace):
        from markdown_it import MarkdownIt
        from pygments.formatters import HtmlFormatter

        self.md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
        self.pyg_css = HtmlFormatter(style="friendly").get_style_defs("div.highlight pre")
        self.opts = opts

    # -- LaTeX 保护与修补 ---------------------------------------------------
    @staticmethod
    def _fix_macros(text: str) -> str:
        """MathJax 不带的宏：\\xleftrightarrow（mathtools）用 \\overset 近似。"""
        needle = "\\xleftrightarrow"
        out, i = [], 0
        while True:
            j = text.find(needle, i)
            if j < 0:
                out.append(text[i:])
                return "".join(out)
            out.append(text[i:j])
            k = j + len(needle)
            while k < len(text) and text[k] in " \t":
                k += 1
            if k < len(text) and text[k] == "{":
                depth, m = 0, k
                while m < len(text):
                    if text[m] == "{":
                        depth += 1
                    elif text[m] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    m += 1
                out.append(r"\overset{%s}{\longleftrightarrow}" % text[k + 1:m])
                i = m + 1
            else:
                out.append(needle)
                i = k

    def _protect_math(self, text: str):
        text = self._fix_macros(text)
        store = []

        def stash(content, display):
            store.append((content, display))
            return "@@M%d@@" % (len(store) - 1)

        text = re.sub(r"\$\$(.+?)\$\$", lambda m: stash(m.group(1), True), text, flags=re.S)
        text = re.sub(r"(?<![\\$])\$(?!\$)([^\n$]+?)(?<![\\$])\$(?!\$)",
                      lambda m: stash(m.group(1), False), text)
        return text, store

    def _restore_math(self, fragment: str, store) -> str:
        def repl(m):
            content, display = store[int(m.group(1))]
            raw = html.escape(content.strip(), quote=False)
            if display:
                return '<span class="math-display">\\[%s\\]</span>' % raw
            return '<span class="math-inline">\\(%s\\)</span>' % raw

        return re.sub(r"@@M(\d+)@@", repl, fragment)

    def markdown(self, text: str) -> str:
        protected, store = self._protect_math(text)
        return self._restore_math(self.md.render(protected), store)

    # -- 代码与输出 ---------------------------------------------------------
    @staticmethod
    def code(source: str) -> str:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import PythonLexer

        return highlight(source, PythonLexer(), HtmlFormatter(style="friendly")).strip()

    def outputs(self, outs) -> str:
        parts = []
        for out in outs:
            kind = out.get("output_type")
            data = out.get("data", {}) or {}
            if kind == "stream":
                txt = "".join(out.get("text", []))
                if txt.strip():
                    parts.append('<pre class="stream">%s</pre>' % html.escape(txt.rstrip("\n")))
            elif kind in ("display_data", "execute_result"):
                if "image/png" in data:
                    b64 = "".join(data["image/png"])
                    parts.append('<img class="plot" src="data:image/png;base64,%s" alt="">' % b64)
                elif "image/jpeg" in data:
                    b64 = "".join(data["image/jpeg"])
                    parts.append('<img class="plot" src="data:image/jpeg;base64,%s" alt="">' % b64)
                elif "image/svg+xml" in data:
                    parts.append("".join(data["image/svg+xml"]))
                elif "text/plain" in data:
                    txt = "".join(data["text/plain"])
                    if txt.strip():
                        parts.append('<pre class="plain">%s</pre>' % html.escape(txt.rstrip("\n")))
            elif kind == "error":
                tb = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(out.get("traceback", [])))
                parts.append('<pre class="stream">%s</pre>' % html.escape(tb))
        return "".join(parts)

    def notebook_to_html(self, nb_path: str) -> str:
        with open(nb_path, encoding="utf-8") as f:
            nb = json.load(f)

        body, title = [], None
        for cell in nb.get("cells", []):
            src = "".join(cell.get("source", []))
            ctype = cell.get("cell_type")
            if ctype == "markdown":
                stripped = src.strip()
                m = re.match(r"#\s+(.+)", stripped) if title is None else None
                if m:
                    title = m.group(1).strip()
                    body.append('<div class="doc-title">%s</div>' % html.escape(title))
                    body.append('<hr class="doc-rule">')
                    rest = stripped.split("\n", 1)[1] if "\n" in stripped else ""
                    if rest.strip():
                        body.append(self.markdown(rest))
                    continue
                body.append(self.markdown(src))
            elif ctype == "code":
                if not src.strip():
                    continue
                parts = []
                if self.opts.code != "none":
                    parts.append('<div class="cell-code"><div class="highlight">%s</div>'
                                 % self.code(src))
                if self.opts.outputs != "none":
                    outs = self.outputs(cell.get("outputs", []))
                    if outs:
                        parts.append('<div class="cell-out">%s</div>' % outs)
                if parts:
                    if self.opts.code != "none":
                        parts.append("</div>")
                    body.append("".join(parts))

        doc_title = self.opts.title or title or os.path.splitext(os.path.basename(nb_path))[0]
        css = CSS_TEMPLATE % {
            "paper": self.opts.paper,
            "margin": self.opts.margin,
        }
        return HTML_TEMPLATE % {
            "title": html.escape(doc_title),
            "css": css,
            "pygments": self.pyg_css,
            "body": "\n".join(body),
        }


# ------------------------------------------------------------- 浏览器打印 ----

BROWSERS = {
    "win32": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Chromium\Application\chrome.exe",
    ],
    "darwin": [
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ],
}


def find_browser(preferred: str | None) -> str:
    if preferred:
        if os.path.exists(preferred):
            return preferred
        raise SystemExit("指定的浏览器不存在：%s" % preferred)
    env = os.environ.get("IPYNB2PDF_BROWSER")
    if env and os.path.exists(env):
        return env
    key = "win32" if IS_WIN else "darwin"
    for path in BROWSERS.get(key, []):
        if os.path.exists(path):
            return path
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("未找到 Edge/Chrome，请用 --browser 指定可执行文件路径。")


def print_pdf(html_path: str, pdf_path: str, browser: str, verbose: bool = False) -> None:
    profile = tempfile.mkdtemp(prefix="ipynb2pdf-profile-")
    cmd = [
        browser,
        "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", "--disable-extensions", "--disable-breakpad",
        "--user-data-dir=" + profile,
        "--allow-file-access-from-files",
        "--virtual-time-budget=25000",
        "--run-all-compositor-stages-before-draw",
        "--no-pdf-header-footer",
        "--print-to-pdf=" + pdf_path,
        "file:///" + html_path.replace(os.sep, "/"),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if verbose:
        sys.stderr.write(proc.stderr or "")
    if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) < 10_000:
        raise SystemExit("打印失败，未生成 PDF（浏览器退出码 %s）。\n%s"
                         % (proc.returncode, (proc.stderr or "")[-800:]))


# ---------------------------------------------------------------- PDF 收尾 ----

def stamp_page_numbers(pdf_path: str) -> int | None:
    try:
        import pymupdf
    except ImportError:
        return None
    doc = pymupdf.open(pdf_path)
    total = doc.page_count
    for i, page in enumerate(doc, start=1):
        w, h = page.rect.width, page.rect.height
        page.insert_textbox(
            pymupdf.Rect(w / 2 - 45, h - 28, w / 2 + 45, h - 4),
            "%d / %d" % (i, total),
            fontsize=8.5, color=(0.42, 0.47, 0.53),
            fontname="helv", align=pymupdf.TEXT_ALIGN_CENTER,
        )
    tmp = pdf_path + ".tmp"
    doc.save(tmp, garbage=3, deflate=True)
    doc.close()
    for _ in range(40):
        try:
            os.replace(tmp, pdf_path)
            break
        except PermissionError:
            time.sleep(0.25)
    return total


def check_math(html_path: str, browser: str) -> int:
    """用 --dump-dom 抓渲染后的 DOM，统计 MathJax 报错节点数。"""
    profile = tempfile.mkdtemp(prefix="ipynb2pdf-check-")
    cmd = [
        browser, "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", "--user-data-dir=" + profile,
        "--allow-file-access-from-files", "--virtual-time-budget=25000",
        "--dump-dom", "file:///" + html_path.replace(os.sep, "/"),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return len(re.findall(r"mjx-merror", proc.stdout or ""))


def describe(pdf_path: str) -> str:
    size = os.path.getsize(pdf_path)
    try:
        import pymupdf
        doc = pymupdf.open(pdf_path)
        page = doc[0]
        info = "%d 页，%d×%d pt" % (doc.page_count, round(page.rect.width), round(page.rect.height))
        doc.close()
    except Exception:
        info = "页数未知"
    return "%s，%.1f MB" % (info, size / 1048576)


# ------------------------------------------------------- nbconvert 渲染路径 ----

def nbconvert_version() -> str | None:
    """本解释器里可用的 nbconvert 版本；没有则 None。"""
    import importlib.util
    if importlib.util.find_spec("nbconvert") is None:
        return None
    try:
        from importlib.metadata import version
        return version("nbconvert")
    except Exception:
        return "unknown"


def render_with_nbconvert(nb_path: str, args, tmpdir: str) -> str:
    """调用 `python -m nbconvert --to html --template basic`，返回正文片段。"""
    outdir = os.path.join(tmpdir, "nbconvert")
    os.makedirs(outdir, exist_ok=True)
    cmd = [
        sys.executable, "-m", "nbconvert",
        "--to", "html", "--template", "basic", "--embed-images",
        "--output-dir", outdir,
    ]
    if args.code == "none":
        cmd.append("--no-input")
    if args.outputs == "none":
        cmd.append("--no-output")
    cmd.append(nb_path)

    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(((proc.stderr or "") + (proc.stdout or ""))[-500:])
    produced = [f for f in os.listdir(outdir) if f.lower().endswith((".html", ".htm"))]
    if not produced:
        raise RuntimeError("nbconvert 未产出 HTML")
    with open(os.path.join(outdir, produced[0]), encoding="utf-8") as f:
        return f.read()


def wrap_nbconvert(fragment: str, args) -> str:
    """给片段套上打印外壳（字号、A4 分页、MathJax、代码块样式）。"""
    title = args.title
    if not title:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", fragment, re.S)
        title = re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else "Notebook"
    css = CSS_TEMPLATE % {"paper": args.paper, "margin": args.margin}
    return NBCONVERT_HTML_TEMPLATE % {
        "title": html.escape(title),
        "css": css,
        "extra": NBCONVERT_CSS,
        "body": fragment,
    }


# ------------------------------------------------------------------ 主流程 ----

def convert(nb_path: str, args, browser: str, assets: dict) -> str:
    out_dir = args.outdir or os.path.dirname(os.path.abspath(nb_path))
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(nb_path))[0]
    pdf_path = os.path.join(out_dir, stem + ".pdf")

    with tempfile.TemporaryDirectory(prefix="ipynb2pdf-") as tmp:
        shutil.copyfile(assets["mathjax"], os.path.join(tmp, "tex-svg.js"))

        doc = None
        renderer = "builtin"
        if args.renderer in ("auto", "nbconvert"):
            version = nbconvert_version()
            if version:
                try:
                    doc = wrap_nbconvert(render_with_nbconvert(nb_path, args, tmp), args)
                    renderer = "nbconvert %s" % version
                except Exception as exc:
                    if args.renderer == "nbconvert":
                        raise SystemExit("nbconvert 渲染失败：%s" % exc)
                    print("   (nbconvert 失败，退回内置渲染器：%s)" % str(exc).strip()[:120])
            elif args.renderer == "nbconvert":
                raise SystemExit("指定了 --renderer nbconvert，但当前 Python 没有安装 nbconvert。")
        if doc is None:
            doc = NotebookRenderer(args).notebook_to_html(nb_path)

        html_path = os.path.join(tmp, stem + ".html")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(doc)

        if args.check:
            errors = check_math(html_path, browser)
            if errors:
                print("   ⚠ MathJax 报错节点 %d 个（公式可能未渲染）" % errors)

        print("   %s → %s（渲染器：%s）"
              % (os.path.basename(nb_path), os.path.basename(pdf_path), renderer))
        print_pdf(html_path, pdf_path, browser, args.verbose)

        if args.keep_html:
            keep = os.path.join(out_dir, stem + ".html")
            shutil.copyfile(html_path, keep)
            shutil.copyfile(assets["mathjax"], os.path.join(out_dir, "tex-svg.js"))
            print("   保留 HTML：%s" % keep)

    if not args.no_page_numbers:
        stamp_page_numbers(pdf_path)
    print("   ✓ %s" % describe(pdf_path))
    return pdf_path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="ipynb2pdf",
        description="把 Jupyter notebook 转成 A4 PDF（公式矢量、代码高亮、可选页码）",
    )
    ap.add_argument("notebooks", nargs="*", help="一个或多个 .ipynb 文件")
    ap.add_argument("-o", "--outdir", help="PDF 输出目录（默认与 notebook 同目录）")
    ap.add_argument("--code", choices=["shown", "none"], default="shown",
                    help="是否包含代码单元（默认 shown）")
    ap.add_argument("--outputs", choices=["shown", "none"], default="shown",
                    help="是否包含运行结果/图片（默认 shown）")
    ap.add_argument("--no-page-numbers", action="store_true", help="不添加页码")
    ap.add_argument("--paper", default="A4", help="纸张，默认 A4（可写 Letter）")
    ap.add_argument("--margin", default="16mm 14mm 15mm 14mm", help="页边距")
    ap.add_argument("--title", help="覆盖文档标题")
    ap.add_argument("--browser", help="Edge/Chrome 可执行文件路径")
    ap.add_argument("--renderer", choices=["auto", "nbconvert", "builtin"], default="auto",
                    help="HTML 渲染器：auto 优先用已安装的 nbconvert，否则用内置渲染器")
    ap.add_argument("--keep-html", action="store_true", help="保留中间 HTML")
    ap.add_argument("--check", action="store_true", help="检查 MathJax 公式是否全部渲染")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    if not args.notebooks:
        print("ipynb2pdf %s —— 把 Jupyter notebook 转成 A4 PDF\n" % VERSION)
        print("用法:")
        print("  python ipynb2pdf.py 笔记.ipynb")
        print("  python ipynb2pdf.py a.ipynb b.ipynb -o 输出目录")
        print("  python ipynb2pdf.py 作业.ipynb --code none      # 只保留文字、公式与图表")
        print("\n参数说明见 --help 或同目录 README.md")
        return 1

    missing = [p for p in args.notebooks if not os.path.exists(p)]
    if missing:
        raise SystemExit("找不到文件：" + ", ".join(missing))

    print("ipynb2pdf %s" % VERSION)
    assets = ensure_deps()
    browser = find_browser(args.browser)

    started = time.time()
    results = []
    for nb in args.notebooks:
        results.append(convert(nb, args, browser, assets))
    print("完成 %d 个文件，用时 %.1f 秒。" % (len(results), time.time() - started))
    for r in results:
        print("  " + r)
    return 0


def _force_utf8_stdio() -> None:
    """Windows 控制台默认 cp936/cp1252，中文输出会炸；统一按 UTF-8 写。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


if __name__ == "__main__":
    _force_utf8_stdio()
    sys.exit(main())

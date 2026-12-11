# dsh-ipynb2pdf

把 Jupyter notebook（`.ipynb`）转成**可直接提交/打印的 A4 PDF**的 DeepSeek Harness 插件。

公式渲染成矢量（MathJax），代码高亮（Pygments），matplotlib 图按原始 PNG 内嵌，表格有边框，
标题不孤行、图片与代码块不跨页，页脚带 `n / N` 页码。**不需要 LaTeX、不需要 nbconvert、不需要 pandoc。**

![效果预览](docs/preview.png)

```text
.ipynb ──nbconvert(有则用) / 内置渲染器──▶ HTML ──注入打印CSS+MathJax──▶ 无头Edge打印 ──▶ PDF ──pymupdf加页码──▶ 成品
```

## 先看这些现成项目

notebook → PDF 不是新问题，下面这些项目更成熟，**优先考虑直接用**：

| 项目 | 说明 |
|---|---|
| [nbconvert `--to webpdf`](https://nbconvert.readthedocs.io/en/latest/usage.html) | 官方方案：HTML + Playwright Chromium 打印，无需 LaTeX |
| [nbconvert `--to pdf`](https://nbconvert.readthedocs.io/en/latest/usage.html) | 官方方案：走 LaTeX + pandoc，排版最稳但依赖重 |
| [ipynbtopdf](https://github.com/wangxiaoxiang5599/ipynbtopdf) | 纯浏览器端转换，无后端、无 LaTeX |
| [nb_pdf_template](https://github.com/t-makaro/nb_pdf_template) | 让 PDF 更接近 notebook 原貌的模板 |
| [colab-pdf](https://github.com/brpy/colab-pdf) | Colab 一键导出 PDF 的小脚本 |
| [jupyterexporter](https://pypi.org/project/jupyterexporter/) | CLI/API 形式的 PDF 导出 |
| [jsonyter](https://pypi.org/project/jsonyter/) | 带 webpdf 导出能力 |
| [Quarto](https://quarto.org) | Typst/LaTeX 渲染，适合成书而不只是单篇作业 |

本仓库相对它们的差异只有四点，其余都是重复实现：

1. **做成 DSH 插件**（工具 `ipynb_to_pdf` + skill），agent 能直接调用；
2. **复用系统已装的 Edge/Chrome**，不额外下载 Playwright 的 Chromium（约 150 MB）；
3. **页脚 `n / N` 页码**，nbconvert 不提供；
4. **无需 LaTeX / pandoc / nbconvert**，开箱即用。

如果你的环境已经装了 nbconvert 和 Playwright，`jupyter nbconvert --to webpdf` 是更省事的选择。

## 为什么要单独做

DSH 官方自带 office 套件（`office_convert` / `office_render` / `office_recalculate`），
但 `office_convert` 只接受 Office 格式：

```
$ office_convert(input="作业.ipynb", format="pdf")
Error: cannot convert "作业.ipynb": convert accepts doc, docx, odt,
       xls, xlsx, ods, ppt, pptx, or odp files
```

官方插件目录里也没有 notebook 相关条目（`ipynb` 只作为 MIME 类型出现）。
notebook → HTML 这段已经交给 nbconvert（装了就用），本插件补的是 DSH 集成层：系统浏览器打印 + A4 版式 + 页码。
转完的 PDF 可以继续用官方 `office_render` 按页验收看效果。

## 安装

### 方式一：只要 skill（最省事）

把 `skills/ipynb2pdf/` 复制到 DSH 用户 skill 目录：

```powershell
# Windows
.\install.ps1
# 或手动
Copy-Item .\skills\ipynb2pdf -Destination "$env:USERPROFILE\.dsh\skills\" -Recurse -Force
```

```bash
# macOS / Linux
mkdir -p ~/.dsh/skills && cp -r skills/ipynb2pdf ~/.dsh/skills/
```

之后在任意 DSH 会话里说「把这个 ipynb 转成 PDF」即可，agent 会自动加载该 skill 并调用引擎。

### 方式二：装成插件（带 `ipynb_to_pdf` 工具）

```powershell
# 在 DSH profile 目录里（尚未发布到 npm，可直接装 GitHub 源）
pnpm add github:Bai-qiyu/dsh-ipynb2pdf
```

然后在 profile 的 `cordis.yml` 里加一行：

```yaml
plugins:
  ipynb2pdf: {}
```

插件会同时注册工具 `ipynb_to_pdf` 和 skill `ipynb2pdf`。模型侧调用示例：

```json
{
  "name": "ipynb_to_pdf",
  "arguments": {
    "files": ["第2章_习题解答.ipynb"],
    "outdir": "out",
    "code": "none",
    "pageNumbers": true
  }
}
```

> 也可以克隆仓库后用本地路径装：`pnpm add file:C:\path\to\dsh-ipynb2pdf`。

## 命令行（脱离 DSH 也能用）

```powershell
python engine\ipynb2pdf.py 笔记.ipynb
python engine\ipynb2pdf.py a.ipynb b.ipynb -o D:\out
python engine\ipynb2pdf.py 实验报告.ipynb --code none --check
```

| 参数 | 说明 |
|---|---|
| `-o, --outdir DIR` | 输出目录，默认与 notebook 同目录 |
| `--renderer auto` | `auto`（默认）优先用已安装的 nbconvert，否则用内置渲染器；也可强制 `nbconvert` / `builtin` |
| `--code none` | 不输出代码单元 |
| `--outputs none` | 不输出运行结果与图片 |
| `--no-page-numbers` | 不加页脚页码 |
| `--paper Letter` | 纸张，默认 `A4` |
| `--margin "16mm 14mm"` | 页边距（CSS margin 语法） |
| `--title "标题"` | 覆盖文档标题 |
| `--keep-html` | 保留中间 HTML，便于改 CSS |
| `--check` | 检查公式是否全部渲染（统计 MathJax 报错节点） |
| `--browser PATH` | 指定 Edge/Chrome，或设 `IPYNB2PDF_BROWSER` |
| `-v, --verbose` | 打印浏览器日志 |

## 渲染器：优先用 nbconvert

notebook → HTML 这一步本来就有成熟实现，所以默认**先探测本机 nbconvert**：

| 渲染器 | 何时使用 | 说明 |
|---|---|---|
| `nbconvert`（`--renderer auto` 自动选择） | 本机 `import nbconvert` 成功时 | 调用 `python -m nbconvert --to html --template basic`，只借它的解析与单元渲染；打印、A4 版式、页码仍由本工具负责 |
| `builtin` | 没有 nbconvert 时 | 内置的 JSON→HTML 渲染器，零依赖，效果与上面接近 |

```powershell
python engine\ipynb2pdf.py 笔记.ipynb                  # auto：有 nbconvert 就用
python engine\ipynb2pdf.py 笔记.ipynb --renderer builtin
python engine\ipynb2pdf.py 笔记.ipynb --renderer nbconvert   # 没装则直接报错
```

nbconvert 路径下，公式定界符保持 notebook 原文的 `$…$`，由注入的 MathJax 配置直接识别；
`\xleftrightarrow` 等 mathtools 宏通过 MathJax 的 `macros` 配置补齐。

## 环境要求

- Python 3.9+（引擎）
- Microsoft Edge 或 Google Chrome（无头打印；Windows/macOS 一般已装）
- Node 20+（仅插件形态需要）

首次运行自动下载并缓存依赖，之后离线可用：

| 系统 | 缓存目录 |
|---|---|
| Windows | `%LOCALAPPDATA%\ipynb2pdf\vendor` |
| macOS / Linux | `~/.cache/ipynb2pdf/vendor` |

缓存内容：`markdown-it-py`、`mdurl`、`pygments`、`pymupdf`（可选，用于页码）、`tex-svg.js`（MathJax）。

## 实现要点

1. notebook → HTML 交给成熟实现：**装了 nbconvert 就用它**（`--template basic`），否则用内置渲染器。
2. 本工具只负责 nbconvert 不做的那段：A4 打印 CSS（宋体/雅黑、代码 8.1pt、表格边框、标题不孤行、
   图片与代码块不跨页）、用系统 Edge/Chrome 打印（不下载 Playwright 的 Chromium）、页脚 `n / N`。
3. 公式用本地 MathJax `tex-svg.js` 排成矢量；`\xleftrightarrow` 等 mathtools 宏通过 `macros` 配置补齐。
4. `image/png|jpeg` 以 base64 内嵌，`image/svg+xml` 原样嵌入，均不重采样。
5. pymupdf 补页码并清理对象；pymupdf 不可用时自动跳过页码。

## 常见问题

**公式位置出现红色原文** — MathJax 不认识该宏。在 `engine/ipynb2pdf.py` 的 `_fix_macros()` 里加降级规则，
或用 `\overset` / `\stackrel` 的等价写法；`--check` 可以定位问题页。

**PDF 空白页 / 内容缺失** — MathJax 或大图还没排完。重跑一次；仍不行就把 `print_pdf()` 里的
`--virtual-time-budget=25000` 调大到 `40000`。

**`platform_channel` / named pipe / 拒绝访问** — 受限沙箱（如 DSH 的 workspace-write）禁止 Chromium
创建 IPC 命名管道，需在放宽权限的会话里运行。

**下载依赖报 SSL EOF** — 网络抖动，脚本内置 4 次退避重试；持续失败请检查代理。

**中文显示为方块** — 系统缺少宋体/微软雅黑。Linux 上装 `fonts-noto-cjk`，或在 `CSS_TEMPLATE` 里
换成已有字体。

## 目录结构

```text
dsh-ipynb2pdf/
├── lib/index.js              插件入口：注册 ipynb_to_pdf 工具 + ipynb2pdf skill
├── engine/ipynb2pdf.py       转换引擎（单文件，可独立运行）
├── skills/ipynb2pdf/SKILL.md skill 正文（插件直接读取，也可拷进 ~/.dsh/skills）
├── install.ps1               一键安装 skill
└── .github/workflows/ci.yml  Python 语法检查 + Node 入口加载检查
```

## 许可

MIT

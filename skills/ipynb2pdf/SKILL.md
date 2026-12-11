---
name: ipynb2pdf
description: 把 Jupyter notebook（.ipynb）转成排版良好的 A4 PDF，公式转矢量、代码高亮、可选页码。用户要求「ipynb 转 PDF」「导出作业/实验报告」「把 notebook 打印出来」时使用。
whenToUse: 当用户给出一个或多个 .ipynb 文件并希望得到可直接提交/打印的 PDF，尤其是含中文、LaTeX 公式、matplotlib 图表的课程作业与实验报告。
---

# ipynb2pdf

单文件命令行工具，把 `.ipynb` 渲染成适合打印的 A4 PDF。本目录下的 `ipynb2pdf.py` 是全部实现。

notebook → HTML 优先复用 **nbconvert**（探测到就调 `--template basic`），没装时用内置渲染器；
两条路径都不需要额外 pip 安装：首次运行自动把 markdown-it-py / pygments / pymupdf / MathJax
下载到本地缓存。


## 用法

```powershell
python "$env:USERPROFILE\.dsh\skills\ipynb2pdf\ipynb2pdf.py" 笔记.ipynb
python "$env:USERPROFILE\.dsh\skills\ipynb2pdf\ipynb2pdf.py" a.ipynb b.ipynb -o D:\out
python "$env:USERPROFILE\.dsh\skills\ipynb2pdf\ipynb2pdf.py" 作业.ipynb --code none --outputs none
```

PDF 默认输出到 notebook 同级目录、同名文件。

常用参数：

| 参数 | 作用 |
|---|---|
| `-o, --outdir` | 输出目录 |
| `--renderer auto` | `auto`（默认）有 nbconvert 就用它渲染 HTML，否则用内置渲染器；可强制 `nbconvert` / `builtin` |
| `--code none` | 不输出代码单元（只要文字与结论时用） |
| `--outputs none` | 不输出运行结果与图片 |
| `--no-page-numbers` | 不加「n / N」页脚 |
| `--paper Letter` | 换纸张（默认 A4） |
| `--margin "16mm 14mm"` | 自定义页边距 |
| `--title "..."` | 覆盖文档标题 |
| `--keep-html` | 保留中间 HTML（便于微调 CSS） |
| `--check` | 检查是否有公式没渲染出来（MathJax 报错节点） |
| `--browser <path>` | 指定 Edge/Chrome；也可设环境变量 `IPYNB2PDF_BROWSER` |

## 实现要点（改样式时看这里）

1. notebook → HTML **优先复用 nbconvert**（`python -m nbconvert --to html --template basic --embed-images`），
   本工具只套打印外壳（A4 CSS + 本地 MathJax + 隐藏 prompt/anchor）；没有 nbconvert 时才用内置渲染器（直接解析 JSON）。
2. markdown 用 CommonMark 引擎（markdown-it-py），列表/表格/引用行为与 Jupyter 一致；
   早期用 Python-Markdown 会把「段落紧跟 `- `」的列表吞进段落，已避开。
3. 公式先抽取成占位符再解析 markdown，最后还原成 `\(...\)` / `\[...\]` 交给本目录缓存的
   MathJax `tex-svg.js` 排版，输出矢量字形。`\xleftrightarrow`（mathtools）会自动降级为
   `\overset{…}{\longleftrightarrow}`。
4. `image/png|jpeg` 直接以 base64 内嵌，不重采样；`image/svg+xml` 原样嵌入。
5. 无头 Edge/Chrome `--print-to-pdf` 出 PDF，`--virtual-time-budget` 等 MathJax 排完版。
6. 最后用 pymupdf 补「n / N」页脚并清理对象；pymupdf 不可用时自动跳过页码。
7. CSS 在 `CSS_TEMPLATE`：A4、宋体正文、雅黑标题、代码 8.1pt、图片与代码块不跨页、
   标题后不孤行（`break-after: avoid`）。

## 排错

- **未找到 Edge/Chrome**：`--browser "C:\...\msedge.exe"`。
- **公式显示成红色原文**：MathJax 不认识该宏，在 `_fix_macros` 里加降级规则，或用 `--check` 定位。
- **PDF 只有空白页**：`--virtual-time-budget` 被 MathJax 或大图拖慢时偶发，重跑一次即可；
  顽固时把该值调大到 40000。
- **DSH 沙箱下浏览器起不来**（`platform_channel` / named pipe 报错）：Chromium 需要命名管道 IPC，
  沙箱禁止；此时该命令需要放宽到 danger-full-access 再跑。
- **首跑下载失败（SSL EOF）**：脚本已内置 4 次退避重试，仍失败就检查代理，或手动把
  `tex-svg.js` 和相关 wheel 放进 `%LOCALAPPDATA%\ipynb2pdf\vendor`。

## 与官方 office 套件的关系

DSH 自带的 `office` skill（bundle row：`office-kit` / `tool-office` / `skill-office`）提供
`office_convert`、`office_render`、`office_recalculate`，但 `office_convert` 的入参只接受
doc/docx/odt/xls/xlsx/ods/ppt/pptx/odp，对 `.ipynb` 会直接报错
（`convert accepts doc, docx, odt, xls, xlsx, ods, ppt, pptx, or odp files`），
整个插件目录里也没有 notebook 相关条目。所以 notebook → PDF 这一段官方没有覆盖，由本 skill 补足；
两者互补：转完的 PDF 可以用 `office_render` 直接看页图验收，不必自己写渲染脚本。

## 产物检查清单

1. `python ... ipynb2pdf.py x.ipynb --check` 无「MathJax 报错节点」输出；
2. 报告的页数与目测一致，末页没有大段空白；
3. 用 `office_render` 看第 1 页与含公式/图片的页面（`pages: [1, 7]`），确认公式、表格、页码正常。

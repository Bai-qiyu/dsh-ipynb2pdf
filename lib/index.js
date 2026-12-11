/**
 * dsh-ipynb2pdf â€” a DeepSeek Harness plugin that turns Jupyter notebooks into print-ready PDFs.
 *
 * It contributes two things:
 *   1. the `ipynb_to_pdf` tool, which drives the bundled Python engine (`engine/ipynb2pdf.py`);
 *   2. the `ipynb2pdf` skill, so agents know when and how to use that tool.
 *
 * The engine needs only Python 3.9+ and a locally installed Edge/Chrome; it deliberately avoids
 * nbconvert, pandoc and LaTeX.
 *
 * @module dsh-ipynb2pdf
 */
import { spawn } from "node:child_process";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineTool } from "@deepseek-ai/dsh-tools";

/** Cordis plugin name. */
export const name = "ipynb2pdf";

/** Registries this plugin writes to. */
export const inject = ["tools", "skills"];

const ENGINE = fileURLToPath(new URL("../engine/ipynb2pdf.py", import.meta.url));
const SKILL_DIR = fileURLToPath(new URL("../skills/ipynb2pdf/", import.meta.url));
const SKILL_FILE = new URL("../skills/ipynb2pdf/SKILL.md", import.meta.url);

/** Filesystem providers rank above project/user roots (their ranks are 100â€“500); use a bundled rank. */
const BUNDLED_RANK = 1000;

const SKILL_DESCRIPTION =
  "æŠŠ Jupyter notebookï¼ˆ.ipynbï¼‰è½¬æˆæŽ’ç‰ˆè‰¯å¥½çš„ A4 PDFï¼Œå…¬å¼è½¬çŸ¢é‡ã€ä»£ç é«˜äº®ã€å¯é€‰é¡µç ã€‚" +
  "ç”¨æˆ·è¦æ±‚ã€Œipynb è½¬ PDFã€ã€Œå¯¼å‡ºä½œä¸š/å®žéªŒæŠ¥å‘Šã€ã€ŒæŠŠ notebook æ‰“å°å‡ºæ¥ã€æ—¶ä½¿ç”¨ã€‚";

const TOOL_DESCRIPTION = [
  "Convert one or more Jupyter notebooks (.ipynb) into print-ready A4 PDFs.",
  "Markdown is parsed as CommonMark, LaTeX is typeset to vector SVG by MathJax, matplotlib images are",
  "embedded from the notebook outputs, and the result is printed by headless Edge/Chrome.",
  "PDFs are written next to each notebook unless `outdir` is given.",
].join(" ");

/**
 * Strip a leading YAML frontmatter block; the provider supplies name/description itself.
 * @param {string} markdown - the raw SKILL.md text.
 * @returns {string} the body only.
 */
function stripFrontmatter(markdown) {
  const match = /^---\r?\n[\s\S]*?\r?\n---\r?\n?/.exec(markdown);
  return match ? markdown.slice(match[0].length) : markdown;
}

/** @returns {string} the Python interpreter used to run the engine. */
function pythonExecutable() {
  if (process.env.IPYNB2PDF_PYTHON) return process.env.IPYNB2PDF_PYTHON;
  return process.platform === "win32" ? "python" : "python3";
}

/**
 * Run the bundled engine for one batch of notebooks.
 * @param {string[]} files - notebook paths.
 * @param {string[]} extraArgs - CLI flags translated from the tool arguments.
 * @returns {Promise<{ stdout: string, stderr: string }>}
 */
function runEngine(files, extraArgs) {
  const args = [ENGINE, ...files, ...extraArgs];
  return new Promise((resolve, reject) => {
    const child = spawn(pythonExecutable(), args, {
      env: { ...process.env, PYTHONIOENCODING: "utf-8" },
      windowsHide: true,
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString("utf8");
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf8");
    });
    child.on("error", (error) => {
      reject(
        new Error(
          `æ— æ³•å¯åŠ¨ Pythonï¼ˆ${pythonExecutable()}ï¼‰ï¼š${error.message}ã€‚` +
            "è¯·å®‰è£… Python 3.9+ï¼Œæˆ–ç”¨ IPYNB2PDF_PYTHON æŒ‡å‘è§£é‡Šå™¨ã€‚",
        ),
      );
    });
    child.on("close", (code) => {
      if (code === 0) resolve({ stdout, stderr });
      else reject(new Error(`ipynb2pdf é€€å‡ºç  ${code}\n${stderr || stdout}`.trim()));
    });
  });
}

/** Skill provider backed by the checked-in SKILL.md. */
const provider = {
  name: "ipynb2pdf",
  list: () =>
    Promise.resolve([
      {
        name: "ipynb2pdf",
        description: SKILL_DESCRIPTION,
        invocation: { modelInvocable: true, userInvocable: true },
        provider: "ipynb2pdf",
        source: "bundled",
        resourceBase: { kind: "directory", path: SKILL_DIR },
        rank: BUNDLED_RANK,
        locator: SKILL_FILE,
      },
    ]),
  async get() {
    return {
      name: "ipynb2pdf",
      description: SKILL_DESCRIPTION,
      invocation: { modelInvocable: true, userInvocable: true },
      provider: "ipynb2pdf",
      source: "bundled",
      resourceBase: { kind: "directory", path: SKILL_DIR },
      content: stripFrontmatter(await readFile(SKILL_FILE, "utf8")),
    };
  },
};

/**
 * Register the skill provider and the `ipynb_to_pdf` tool.
 * @param {import('@deepseek-ai/cordis').Context} ctx - registrant context.
 */
export function apply(ctx) {
  ctx.skills.registerProvider(() => provider);

  ctx.tools.register(
    defineTool({
      name: "ipynb_to_pdf",
      description: TOOL_DESCRIPTION,
      parameters: {
        files: {
          type: "array",
          required: true,
          items: { type: "string" },
          description: "Notebook paths (.ipynb), absolute or relative to the workspace root.",
        },
        outdir: {
          type: "string",
          description: "Output directory. Defaults to each notebook's own directory.",
        },
        code: {
          type: "string",
          enum: ["shown", "none"],
          description: "Include code cells. Defaults to shown.",
        },
        outputs: {
          type: "string",
          enum: ["shown", "none"],
          description: "Include stored outputs and plots. Defaults to shown.",
        },
        pageNumbers: {
          type: "boolean",
          description: "Stamp `n / N` footers. Defaults to true.",
        },
        check: {
          type: "boolean",
          description: "Verify every formula typeset (reports MathJax error nodes). Defaults to false.",
        },
        renderer: {
          type: "string",
          enum: ["auto", "nbconvert", "builtin"],
          description:
            "HTML renderer. auto (default) reuses nbconvert when the Python environment has it, otherwise the built-in renderer.",
        },
      },
      output: {
        schema: {
          type: "object",
          additionalProperties: false,
          properties: {
            pdfs: { type: "array", required: true, items: { type: "string" } },
            log: { type: "string", required: true },
          },
        },
        render: (_args, value) => [
          {
            type: "text",
            text:
              value.pdfs.length === 1
                ? `Generated ${value.pdfs[0]}`
                : `Generated ${value.pdfs.length} PDFs:\n${value.pdfs.join("\n")}`,
          },
        ],
      },
      async execute(args) {
        if (!args.files || args.files.length === 0) {
          throw new Error("ipynb_to_pdf éœ€è¦è‡³å°‘ä¸€ä¸ª .ipynb è·¯å¾„");
        }
        const extra = [];
        if (args.outdir) extra.push("-o", args.outdir);
        if (args.code) extra.push("--code", args.code);
        if (args.outputs) extra.push("--outputs", args.outputs);
        if (args.pageNumbers === false) extra.push("--no-page-numbers");
        if (args.check) extra.push("--check");
        if (args.renderer) extra.push("--renderer", args.renderer);

        const { stdout, stderr } = await runEngine(args.files, extra);
        const pdfs = args.files.map((file) => {
          const base = path.basename(file).replace(/\.ipynb$/i, "");
          const dir = args.outdir || path.dirname(file);
          return path.join(dir, base + ".pdf");
        });
        return { pdfs, log: (stdout + stderr).trim().split(/\r?\n/).slice(-8).join("\n") };
      },
      presentCall: (args) => ({
        card: "generic",
        title: "Convert notebooks to PDF",
        kind: "other",
        rawInput: args.files,
      }),
    }),
  );
}

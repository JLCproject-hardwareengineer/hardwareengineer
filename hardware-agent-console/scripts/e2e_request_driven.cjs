/* eslint-disable */
/**
 * Playwright E2E for the request-driven AI Agent Console.
 *
 * Covers:
 *  A. PCB generation (9 steps) with live mock AI Agent API, one step per user request,
 *     progressive generation dialog + file preview, approval gate, approval and BOM handling.
 *  B. SMT assembly generation (8 steps) with live AI, matching table and generated files.
 *  C. 3D modeling generation (8 steps) with local-engine fallback after clearing the key,
 *     STL download verification and generation workbench screenshots.
 */

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright-core");

const BASE_URL = process.env.BASE_URL || "http://127.0.0.1:8000/";
const SHOT_DIR = path.resolve(
  __dirname,
  "..",
  "screenshots",
  "request-driven",
);
const CHROME_PATH =
  process.env.CHROME_PATH ||
  "C:/Users/appler/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe";

fs.mkdirSync(SHOT_DIR, { recursive: true });

function log(...args) {
  console.log("[e2e]", ...args);
}

function assert(condition, message) {
  if (!condition) {
    throw new Error(`ASSERTION FAILED: ${message}`);
  }
}

async function shot(page, name) {
  const file = path.join(SHOT_DIR, name);
  await page.screenshot({ path: file, fullPage: false });
  log("screenshot", name);
}

async function waitText(page, selector, expected, timeout = 20000) {
  await page.waitForFunction(
    ({ selector, expected }) => {
      const node = document.querySelector(selector);
      return Boolean(node && (node.textContent || "").includes(expected));
    },
    { selector, expected },
    { timeout },
  );
}

async function waitProgress(page, expected, timeout = 25000) {
  await page.waitForFunction(
    (expectedCount) => {
      const node = document.querySelector(
        '[data-testid="awaiting-banner"], [data-testid="approval-gate"]',
      );
      if (!node) return false;
      const match = (node.textContent || "").match(/(\d+)\/(\d+)/);
      return Boolean(match && Number(match[1]) === expectedCount);
    },
    expected,
    { timeout },
  );
}

async function clickSuggestion(page, index, beforeCompleted) {
  const chip = page.locator(`[data-testid="suggestion-${index}"]`);
  await chip.waitFor({ state: "visible", timeout: 15000 });
  const enabled = await chip.isEnabled();
  if (!enabled) {
    await page.fill('textarea[aria-label="任务描述"]', `请继续执行第 ${beforeCompleted + 1} 步`);
    await page.click('[data-testid="chat-send"]');
    return;
  }
  await chip.click();
}

async function advanceSteps(page, target, options = {}) {
  const { viaInput = false } = options;
  for (;;) {
    const awaiting = page.locator('[data-testid="awaiting-banner"]');
    if ((await awaiting.count()) === 0) break;
    const text = (await awaiting.textContent()) || "";
    const match = text.match(/(\d+)\/(\d+)/);
    if (!match) break;
    const current = Number(match[1]);
    if (current >= target) break;
    log(`advance ${current} -> ${current + 1}`);
    if (viaInput) {
      await page.fill('textarea[aria-label="任务描述"]', `请执行第 ${current + 1} 步并输出风险清单`);
      await page.click('[data-testid="chat-send"]');
    } else {
      await clickSuggestion(page, 0, current);
    }
    await waitProgress(page, current + 1);
  }
}

async function countAssistant(page) {
  return page.locator('[data-testid="chat-message-assistant"]').count();
}

async function openGeneration(page) {
  await page.click('[data-testid="open-generation"]');
  await page.locator('[data-testid="generation-dialog"]').waitFor({ state: "visible" });
}

async function closeTopDialog(page, testId) {
  await page.locator(`[data-testid="${testId}"] button[aria-label="关闭弹窗"]`).click();
  await page.locator(`[data-testid="${testId}"]`).waitFor({ state: "hidden" });
}

async function main() {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  const context = await browser.newContext({
    viewport: { width: 1728, height: 1080 },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("pageerror", (error) => consoleErrors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(`console.error: ${message.text()}`);
    }
  });

  try {
    // ------------------------------------------------------------------
    // 0. Initial state: no auto run, awaiting the first user request
    // ------------------------------------------------------------------
    await page.goto(BASE_URL, { waitUntil: "networkidle" });
    await page.locator('[data-testid="flow-node-1"]').waitFor({ state: "visible" });
    await page.locator('[data-testid="start-with-template"]').waitFor({ state: "visible" });
    await waitText(page, '[data-testid="flow-node-1"]', "解析 PCB 需求");
    assert((await countAssistant(page)) === 0, "console must not auto-start a run");
    const initialPhase = await page.locator('[data-testid="phase-strip"]').textContent();
    assert(initialPhase.includes("尚未开始"), `unexpected initial phase: ${initialPhase}`);
    await shot(page, "01-initial-no-run-waiting-request.png");

    // ------------------------------------------------------------------
    // 1. Configure the AI Agent API through the UI (mock OpenAI endpoint)
    // ------------------------------------------------------------------
    await page.click('[data-testid="agent-config-open"]');
    await page.locator('[data-testid="agent-config-dialog"]').waitFor({ state: "visible" });
    await page.fill('[data-testid="agent-base-url"]', "http://127.0.0.1:8788/v1");
    await page.fill('[data-testid="agent-model"]', "mock-hardware-agent");
    await page.fill('[data-testid="agent-provider"]', "mock-openai");
    await page.fill('[data-testid="agent-api-key"]', "sk-demo-123456");
    await shot(page, "02-agent-config-form.png");
    await page.click('[data-testid="agent-save"]');
    await page.waitForSelector('[data-testid="header-agent-mode"][data-agent-mode="live"]', {
      timeout: 15000,
    });
    await page.click('[data-testid="agent-test"]');
    await page.waitForSelector('[data-testid="agent-test-result"][data-ok="true"]', {
      timeout: 15000,
    });
    await shot(page, "03-agent-config-live-tested.png");
    await closeTopDialog(page, "agent-config-dialog");

    // ------------------------------------------------------------------
    // 2. PCB generation flow — one step per user request, live AI
    // ------------------------------------------------------------------
    await page.fill(
      'textarea[aria-label="任务描述"]',
      "设计一块 4 层 STM32+ESP32 开发板，80×50 mm、1.6 mm 板厚、沉金工艺、5 片打样；先执行第 1 步。",
    );
    await page.click('[data-testid="chat-send"]');
    await waitProgress(page, 1);
    await page.waitForSelector(
      '[data-testid="chat-message-assistant"][data-source="live_ai"]',
      { timeout: 20000 },
    );
    assert((await countAssistant(page)) === 1, "one request must produce exactly one step reply");
    await waitText(page, '[data-testid="awaiting-banner"]', "生成原理图与网表");
    const node1 = await page.locator('[data-testid="flow-node-1"]').getAttribute("data-node-status");
    const node2 = await page.locator('[data-testid="flow-node-2"]').getAttribute("data-node-status");
    const node3 = await page.locator('[data-testid="flow-node-3"]').getAttribute("data-node-status");
    assert(node1 === "done" && node2 === "active" && node3 === "idle", `node states ${node1}/${node2}/${node3}`);
    await shot(page, "04-pcb-step1-live-ai-awaiting-request.png");

    // User clicks the suggested request -> exactly one more step (no auto chain).
    await clickSuggestion(page, 0, 1);
    await waitProgress(page, 2);
    await page.waitForFunction(
      () => document.querySelectorAll('[data-testid="chat-message-assistant"]').length >= 2,
      undefined,
      { timeout: 15000 },
    );
    await shot(page, "05-pcb-step2-suggestion-click.png");

    // Advance step by step via suggestion chips (each click = one user request).
    await advanceSteps(page, 8);
    await waitText(page, '[data-testid="awaiting-banner"]', "选择打样工艺");

    // Generation workbench mid-flow: outputs unlocked up to step 8.
    await openGeneration(page);
    const outputsText = await page.locator('[data-testid="generation-dialog"]').textContent();
    assert(outputsText.includes("gerber_manifest.json"), "gerber manifest should be unlocked at step 8");
    assert(outputsText.includes("pcb_requirements.json"), "requirements file should be unlocked");
    await shot(page, "06-pcb-generation-mid-flow.png");
    await page.click('[data-testid="output-preview-gerber_manifest.json"]');
    await page.locator('[data-testid="output-preview-pane"]').waitFor({ state: "visible" });
    await page.locator('[data-testid="output-preview-pane"] pre').waitFor({ state: "visible" });
    await shot(page, "07-pcb-generation-preview-gerber.png");
    await closeTopDialog(page, "generation-dialog");

    // Final step -> approval gate (never submit automatically).
    await clickSuggestion(page, 0, 8);
    await page.locator('[data-testid="approval-gate"]').waitFor({ state: "visible", timeout: 20000 });
    await waitText(page, '[data-testid="approval-gate"]', "9/9");
    assert((await page.locator('[data-testid="awaiting-banner"]').count()) === 0, "no awaiting banner at gate");
    const gerberBadge = await page.locator('[data-testid="gerber-diff-badge"]').textContent();
    assert(gerberBadge.includes("2 项差异"), `expected 2 PCB diffs, got ${gerberBadge}`);
    await shot(page, "08-pcb-step9-approval-gate.png");

    // Resolve both mismatch rows by hand inside the check table.
    for (const key of ["layers", "copper"]) {
      const row = page.locator(`[data-testid="gerber-row-${key}"]`);
      if ((await row.count()) > 0) {
        await page.click(`button[aria-label="对${key === "layers" ? "层数" : "铜厚"}使用解析值"]`);
      }
    }
    await waitText(page, '[data-testid="gerber-progress"]', "2/2");
    await shot(page, "09-pcb-diffs-resolved.png");

    // Approval gate dialog: shows snapshot and explicit confirmation only.
    await page.click('[data-testid="approval-gate"] button:has-text("审阅审批门")');
    await page.locator('[data-testid="approval-gate-dialog"]').waitFor({ state: "visible" });
    await waitText(page, '[data-testid="approval-gate-dialog"]', "PCB-20261217-0417");
    await shot(page, "10-pcb-approval-dialog.png");
    await page.click('[data-testid="approval-confirm"]');
    await page.locator('[data-testid="done-banner"]').waitFor({ state: "visible", timeout: 20000 });
    await page.waitForFunction(
      () => document.querySelector('[data-testid="run-status-pill"]')?.getAttribute("data-status") === "done",
      undefined,
      { timeout: 15000 },
    );

    // BOM rows: accept the alternative and skip the unmatched row.
    const partialBtn = page
      .locator('[data-testid^="bom-row-"][data-match-status="partial"]')
      .first()
      .locator('button:has-text("接受替代料")');
    if ((await partialBtn.count()) > 0) {
      await partialBtn.click();
    }
    const noneRow = page.locator('[data-testid^="bom-row-"][data-match-status="none"]').first();
    if ((await noneRow.count()) > 0) {
      await noneRow.locator('button:has-text("跳过该行")').click();
    }
    await page.waitForFunction(
      () => {
        const node = document.querySelector('[data-testid="bom-confirmed-count"]');
        const match = (node?.textContent || "").match(/(\d+)\/(\d+)/);
        return Boolean(match && match[1] === match[2]);
      },
      undefined,
      { timeout: 15000 },
    );
    await page.waitForFunction(
      () => {
        const button = document.querySelector('[data-testid="gerber-submit"]');
        return Boolean(button && !button.disabled);
      },
      undefined,
      { timeout: 10000 },
    );
    await shot(page, "11-pcb-approved-bom-confirmed.png");

    // Final generation workbench for PCB.
    await openGeneration(page);
    const pcbGen = await page.locator('[data-testid="generation-dialog"]').textContent();
    assert(pcbGen.includes("PCB 生成工作台"), "PCB generation title expected");
    assert(pcbGen.includes("enclosure.stl") === false, "PCB run must not expose STL");
    await shot(page, "12-pcb-generation-final.png");
    await closeTopDialog(page, "generation-dialog");

    // ------------------------------------------------------------------
    // 3. SMT assembly generation flow — live AI
    // ------------------------------------------------------------------
    await page.click('[data-testid="scenario-smt_assembly"]');
    await page.waitForFunction(
      () =>
        (document.querySelector('[data-testid="flow-node-1"]')?.textContent || "").includes(
          "解析 SMT 贴片需求",
        ),
      undefined,
      { timeout: 15000 },
    );
    await waitText(page, '[data-testid="phase-strip"]', "尚未开始");
    await page.fill(
      'textarea[aria-label="任务描述"]',
      "按 5 片 PCBA 打样生成 SMT 贴片方案：解析 Gerber/BOM/坐标，先执行第 1 步。",
    );
    await page.click('[data-testid="chat-send"]');
    await waitProgress(page, 1);
    await advanceSteps(page, 3);
    await waitText(page, '[data-testid="gerber-diff-badge"]', "2 项差异");
    await shot(page, "13-smt-step3-params-checked.png");

    await clickSuggestion(page, 0, 3);
    await waitProgress(page, 4);
    await page.waitForFunction(
      () => document.querySelectorAll('[data-testid="bom-row-1"]').length > 0,
      undefined,
      { timeout: 15000 },
    );
    await shot(page, "14-smt-step4-bom-match-table.png");

    await advanceSteps(page, 8);
    await page.locator('[data-testid="approval-gate"]').waitFor({ state: "visible", timeout: 20000 });
    await waitText(page, '[data-testid="approval-gate"]', "8/8");
    await shot(page, "15-smt-gate-approval.png");

    await openGeneration(page);
    const smtGen = await page.locator('[data-testid="generation-dialog"]').textContent();
    assert(smtGen.includes("SMT 贴片生成工作台"), "SMT generation title expected");
    assert(smtGen.includes("smt_program.json"), "SMT program file expected");
    assert(smtGen.includes("reflow_profile.csv"), "reflow profile file expected");
    await page.click('[data-testid="output-preview-bom_match_table.csv"]');
    await page.locator('[data-testid="output-preview-pane"] pre').waitFor({ state: "visible" });
    await shot(page, "16-smt-generation-and-preview.png");
    await closeTopDialog(page, "generation-dialog");

    // Resolve SMT mismatches and approve.
    for (const key of ["layers", "quantity"]) {
      const label = key === "layers" ? "层数" : "数量";
      const button = page.locator(`button[aria-label="对${label}使用解析值"]`);
      if ((await button.count()) > 0) {
        await button.first().click();
      }
    }
    await page.click('[data-testid="approval-gate"] button:has-text("审阅审批门")');
    await page.locator('[data-testid="approval-gate-dialog"]').waitFor({ state: "visible" });
    await waitText(page, '[data-testid="approval-gate-dialog"]', "SMT-20261217-0842");
    await page.click('[data-testid="approval-confirm"]');
    await page.locator('[data-testid="done-banner"]').waitFor({ state: "visible", timeout: 20000 });
    await shot(page, "17-smt-approved-done.png");

    // ------------------------------------------------------------------
    // 4. 3D modeling generation flow — clear key to prove local fallback
    // ------------------------------------------------------------------
    await page.click('[data-testid="scenario-print_modeling"]');
    await page.waitForFunction(
      () =>
        (document.querySelector('[data-testid="flow-node-1"]')?.textContent || "").includes(
          "解析 3D 建模需求",
        ),
      undefined,
      { timeout: 15000 },
    );
    await page.click('[data-testid="agent-config-open"]');
    await page.locator('[data-testid="agent-config-dialog"]').waitFor({ state: "visible" });
    await page.click('[data-testid="agent-clear-key"]');
    await page.waitForSelector('[data-testid="header-agent-mode"][data-agent-mode="local"]', {
      timeout: 15000,
    });
    await shot(page, "18-agent-config-cleared-local.png");
    await closeTopDialog(page, "agent-config-dialog");

    await page.fill(
      'textarea[aria-label="任务描述"]',
      "根据 4 层 80×50 mm 板框生成 PETG 外壳 3D 模型（92×64×28 mm），先执行第 1 步。",
    );
    await page.click('[data-testid="chat-send"]');
    await waitProgress(page, 1);
    await page.waitForSelector(
      '[data-testid="chat-message-assistant"][data-source="local_engine"]',
      { timeout: 20000 },
    );
    await waitText(page, '[data-testid="awaiting-banner"]', "提取板框 / 接口 / 限高");
    await shot(page, "19-print-step1-local-engine-fallback.png");

    await advanceSteps(page, 4);
    await waitText(page, '[data-testid="awaiting-banner"]', "提取模型打印参数");
    await openGeneration(page);
    const printGen4 = await page.locator('[data-testid="generation-dialog"]').textContent();
    assert(printGen4.includes("enclosure.stl"), "STL should unlock at step 4");
    await page.click('[data-testid="output-preview-enclosure.stl"]');
    await page.locator('[data-testid="output-preview-pane"] pre').waitFor({ state: "visible" });
    await waitText(page, '[data-testid="output-preview-pane"]', "solid jlc_enclosure");
    await shot(page, "20-print-step4-stl-preview.png");
    await closeTopDialog(page, "generation-dialog");

    await advanceSteps(page, 8);
    await page.locator('[data-testid="approval-gate"]').waitFor({ state: "visible", timeout: 20000 });
    await waitText(page, '[data-testid="approval-gate"]', "8/8");
    await waitText(page, '[data-testid="gerber-diff-badge"]', "2 项差异");
    await shot(page, "21-print-step8-gate-with-model-diffs.png");

    await openGeneration(page);
    const printGen = await page.locator('[data-testid="generation-dialog"]').textContent();
    assert(printGen.includes("3D 打印建模工作台"), "3D generation title expected");
    assert(printGen.includes("slice_estimate.json"), "slice estimate file expected");
    assert(printGen.includes("model_params.json"), "model params file expected");
    await shot(page, "22-print-generation-final.png");

    // STL download via the real output endpoint (must be a watertight solid).
    const runId = await page.evaluate(() => {
      const el = document.querySelector('[data-testid="header-run-id"]');
      return el?.getAttribute("title") || "";
    });
    assert(runId.startsWith("run_"), `could not read run id: ${runId}`);
    const stlResp = await context.request.get(
      `${BASE_URL.replace(/\/$/, "")}/api/hardware/runs/${runId}/outputs/enclosure.stl`,
    );
    assert(stlResp.status() === 200, `STL download status ${stlResp.status()}`);
    const stlText = await stlResp.text();
    const solidName = stlText.trim().split(/\r?\n/)[0].replace(/^solid /, "");
    assert(stlText.startsWith("solid jlc_enclosure"), "STL must start with a named solid");
    assert(
      stlText.trim().endsWith(`endsolid ${solidName}`),
      `STL footer must match header solid name (${solidName})`,
    );
    assert(
      (stlText.match(/facet normal/g) || []).length === 28,
      "STL must contain 28 facets for the watertight enclosure",
    );
    log("STL download OK", solidName, stlText.length, "bytes");
    await closeTopDialog(page, "generation-dialog");

    // Dismiss missing-key dialog state and show the final 3D workspace.
    await page.locator('[data-testid="flow-node-8"]').scrollIntoViewIfNeeded();
    await shot(page, "23-print-final-workspace.png");

    // Verify unknown/unreleased output is 404.
    const missing = await context.request.get(
      `${BASE_URL.replace(/\/$/, "")}/api/hardware/runs/${runId}/outputs/not_a_file.bin`,
    );
    assert(missing.status() === 404, `unknown output expected 404, got ${missing.status()}`);

    if (consoleErrors.length > 0) {
      log("browser console errors:", consoleErrors.join(" | "));
    }
    log("E2E PASSED");
    fs.writeFileSync(
      path.join(SHOT_DIR, "e2e-result.json"),
      JSON.stringify(
        {
          ok: true,
          shots: fs.readdirSync(SHOT_DIR).filter((name) => name.endsWith(".png")).sort(),
          consoleErrors,
        },
        null,
        2,
      ),
    );
  } catch (error) {
    await shot(page, "zz-failure.png").catch(() => {});
    log("E2E FAILED:", error instanceof Error ? error.stack : error);
    if (consoleErrors.length > 0) {
      log("browser console errors:", consoleErrors.join(" | "));
    }
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
}

main();

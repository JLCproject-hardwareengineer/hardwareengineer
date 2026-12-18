/* eslint-disable */
/**
 * Playwright E2E for the Studio v2 features (port 8010):
 *   - pin editor: change net / swap pads on a component -> re-route -> DRC -> 3D
 *   - library: batch incremental sync panel with preset chips
 *   - library part detail: edit pin map (save -> restore official)
 *   - live bulk sync job (single custom keyword) with progress bar
 *
 * Run: NODE_PATH=<node workspace node_modules> node scripts/e2e_studio_v2.cjs
 */

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright-core");

const API_BASE = process.env.STUDIO_API_BASE || "http://127.0.0.1:8010/api/studio";
const BASE_URL = process.env.STUDIO_BASE_URL || "http://127.0.0.1:8010/studio";
const SHOT_DIR = path.resolve(__dirname, "..", "screenshots", "studio");
const CHROME_PATH =
  process.env.CHROME_PATH || "C:/Users/appler/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe";

fs.mkdirSync(SHOT_DIR, { recursive: true });

function log(...args) {
  console.log("[studio-v2-e2e]", ...args);
}

function assert(condition, message) {
  if (!condition) throw new Error(`ASSERTION FAILED: ${message}`);
}

async function shot(page, name) {
  const file = path.join(SHOT_DIR, name);
  await page.screenshot({ path: file, fullPage: false });
  log("saved", path.relative(process.cwd(), file));
}

(async () => {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--disable-dev-shm-usage"],
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: "zh-CN" });
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (e) => pageErrors.push(String(e.message || e)));
  page.on("console", (m) => {
    if (m.type() === "error" && !/WebGL|GPU stall|Failed to load resource/i.test(m.text())) pageErrors.push("console: " + m.text());
  });

  try {
    // ---------------------------------------------------------------- project
    const createRes = await fetch(`${API_BASE}/projects`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: "60x45mm 两层蓝色板，STM32F103 + AHT20 传感器，2 颗 LED，带 SWD，快速布线", strategy: "fast" }),
    });
    assert(createRes.ok, "create project failed");
    const project = await createRes.json();
    log("project", project.id, project.summary.title, `${project.summary.routed_connections}/${project.summary.total_connections}`);

    await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("text=Hardware Agent Studio · PCB 板级设计工作台", { timeout: 20000 });
    await page.waitForFunction(() => /官方封装\s*\d+/.test(document.body.innerText), { timeout: 15000 });
    await page.waitForSelector(`aside >> text=${project.summary.title}`, { timeout: 15000 });
    await page.locator("aside").locator("button", { hasText: project.summary.title }).first().click();
    await page.waitForSelector("text=应用引脚", { state: "attached", timeout: 1000 }).catch(() => {});
    await page.waitForFunction(() => /r1/.test(document.body.innerText), { timeout: 30000 });

    // ---------------------------------------------------------------- pin editor
    await page.click("role=tab[name=/引脚编辑/]");
    await page.waitForSelector("text=引脚编辑 · PIN EDITOR", { timeout: 15000 });
    await page.waitForSelector('[data-testid="pin-comp-U1"]', { timeout: 15000 });
    await page.click('[data-testid="pin-comp-U1"]');
    await page.waitForSelector('[aria-label="U1 焊盘 1 网络"]', { timeout: 15000 });
    await page.waitForTimeout(500);
    await shot(page, "17-pin-editor.png");

    // 0) type pages: filter by component type, then jump back to MCU via its chip
    const typeGroup = page.locator('[role="group"][aria-label="按元件类型分页"]');
    await typeGroup.waitFor({ timeout: 5000 });
    const chipLabels = await typeGroup.locator("button").allInnerTexts();
    log("type chips:", chipLabels.map((t) => t.replace(/\s+/g, " ").trim()).join(" | "));
    assert(chipLabels.length >= 4 && /全部/.test(chipLabels[0]) && /MCU/.test(chipLabels[1]), "type chips should list all + MCU first");
    await typeGroup.locator("button", { hasText: "电容" }).first().click();
    await page.waitForSelector("text=类型：电容", { timeout: 5000 });
    await page.waitForSelector('[aria-label="C1 焊盘 1 网络"]', { timeout: 5000 });
    const readFooter = async () =>
      (await page.locator('[aria-label="每页元件数"]').locator("xpath=parent::div").innerText()).replace(/\s+/g, " ").trim();
    const capPageText = await readFooter();
    log("cap page footer:", capPageText);
    assert(/第 1\/\d+ 页 · 14 个/.test(capPageText), "capacitor type should be filtered and paginated");
    assert(!(await page.locator('[data-testid="pin-comp-U1"]').count()), "U1 should be hidden while viewing 电容 type");
    await shot(page, "17b-pin-type-page.png");
    const nextBtn = page.locator('[aria-label="下一页"]');
    if (await nextBtn.isEnabled()) {
      await nextBtn.click();
      await page.waitForFunction(() => {
        const sel = document.querySelector('[aria-label="每页元件数"]');
        const txt = sel && sel.parentElement ? sel.parentElement.textContent || "" : "";
        return /第 2\/\d+ 页/.test(txt);
      }, { timeout: 5000 });
      const capPage2 = await readFooter();
      log("cap page 2 footer:", capPage2);
      assert(/第 2\/\d+ 页 · 14 个/.test(capPage2), "next-page button should advance within the type");
      await page.click('[aria-label="上一页"]');
      await page.waitForFunction(() => {
        const sel = document.querySelector('[aria-label="每页元件数"]');
        const txt = sel && sel.parentElement ? sel.parentElement.textContent || "" : "";
        return /第 1\/\d+ 页/.test(txt);
      }, { timeout: 5000 });
    }
    await typeGroup.locator("button", { hasText: "MCU 主控" }).first().click();
    await page.waitForSelector('[aria-label="U1 焊盘 1 网络"]', { timeout: 5000 });
    await page.waitForSelector('[data-testid="pin-comp-U1"]', { timeout: 5000 });

    // 1) change pad 1 net to GND
    await page.selectOption('[aria-label="U1 焊盘 1 网络"]', "GND");
    await page.waitForSelector("text=U1.1 → GND", { timeout: 5000 });

    // 2) swap pads 2 and 5 on U1 (different nets)
    const rowButton = (padNum) =>
      page.locator("tr", { has: page.locator(`select[aria-label="U1 焊盘 ${padNum} 网络"]`) }).locator("button");
    const net2 = await page.locator('[aria-label="U1 焊盘 2 网络"]').inputValue();
    const net5 = await page.locator('[aria-label="U1 焊盘 5 网络"]').inputValue();
    assert(net2 !== net5, `pads 2/5 should be on different nets (got ${net2} / ${net5})`);
    await rowButton("2").click();
    await page.waitForSelector("text=已选择交换源", { timeout: 5000 });
    await rowButton("5").click();
    await page.waitForSelector("text=U1.2 ⇄ U1.5（交换网络）", { timeout: 5000 });
    await page.waitForTimeout(300);
    await shot(page, "18-pin-edits-staged.png");

    await page.click("button:has-text('应用并重新布线')");
    await page.waitForSelector("text=处引脚修改并重新布线", { timeout: 90000 });
    await page.waitForTimeout(700);
    const appliedText = await page.evaluate(() => {
      const b = Array.from(document.querySelectorAll("b")).find((el) => (el.textContent || "").includes("已应用"));
      return b && b.parentElement ? b.parentElement.innerText : "";
    });
    log("applied:", appliedText.replace(/\s+/g, " ").slice(0, 200));
    assert(/U1\.1/.test(appliedText) && /GND/.test(appliedText), "net change should be reported");
    assert(/U1\.2/.test(appliedText) && /U1\.5/.test(appliedText), "pad swap should be reported");
    assert(await page.locator("text=r2").count(), "revision badge should be r2 after re-route");
    await shot(page, "19-pin-applied.png");

    // 2D layout reflects the re-route
    await page.click("role=tab[name=/2D 布线/]");
    await page.waitForSelector('[data-testid="board-2d-svg"]', { timeout: 10000 });
    await page.waitForTimeout(500);
    await shot(page, "20-layout-after-pin-edit.png");

    // ---------------------------------------------------------------- library sync panel
    await page.click("role=tab[name=/元件库/]");
    await page.waitForSelector("text=批量增量同步 · 按品类把官方库越扩越大", { timeout: 15000 });
    await page.waitForSelector("button:has-text('MCU / 主控')", { timeout: 15000 });
    await page.locator("text=批量增量同步 · 按品类把官方库越扩越大").scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    await shot(page, "21-library-batch-sync.png");

    // ---------------------------------------------------------------- library pin map editor (AMS1117-5.0 synced earlier)
    await page.fill("input[placeholder*='搜索料号']", "AMS1117");
    await page.waitForFunction(() => /共\s*[1-9]\d*\s*个元件/.test(document.body.innerText), { timeout: 10000 });
    await page.waitForTimeout(400);
    await page.locator("button", { hasText: "C6187" }).first().click();
    await page.waitForSelector("role=dialog", { timeout: 10000 });
    await page.waitForSelector("[role=dialog] >> text=引脚映射 · PIN MAP", { timeout: 10000 });
    const dialog = page.locator("[role=dialog]");
    await dialog.locator("button:has-text('编辑引脚')").click();
    await page.waitForSelector('[aria-label="第 1 脚名称"]', { timeout: 5000 });
    const firstName = dialog.locator('[aria-label="第 1 脚名称"]').first();
    await firstName.fill("VCC_EDITED");
    await page.waitForTimeout(250);
    await dialog.locator("button:has-text('保存引脚')").click();
    await page.waitForSelector("[role=dialog] >> text=已修改", { timeout: 10000 });
    await page.waitForSelector("[role=dialog] >> button:has-text('恢复官方')", { timeout: 5000 });
    await page.waitForTimeout(300);
    await shot(page, "22-library-pin-editor.png");
    const savedPins = await (await fetch(`${API_BASE}/library/parts/C6187`)).json();
    assert(savedPins.symbol.edited === true && savedPins.symbol.pins[0].name === "VCC_EDITED", "pin map edit should persist");
    assert(savedPins.symbol.original_pins && savedPins.symbol.original_pins[0].name !== "VCC_EDITED", "original pins must be preserved");
    await dialog.locator("button:has-text('恢复官方')").click();
    await page.waitForSelector("[role=dialog] >> text=恢复为官方原始引脚映射", { timeout: 10000 });
    const resetPins = await (await fetch(`${API_BASE}/library/parts/C6187`)).json();
    assert(resetPins.symbol.edited === false, "reset should clear edited flag");
    assert(resetPins.symbol.pins[0].name === savedPins.symbol.original_pins[0].name, "reset should restore official pin names");
    await dialog.locator("button[aria-label='关闭']").click();
    await page.waitForTimeout(250);
    await page.fill("input[placeholder*='搜索料号']", "");
    await page.waitForFunction(() => /共\s*\d+\s*个元件/.test(document.body.innerText), { timeout: 10000 });

    // ---------------------------------------------------------------- live batch sync job (single custom keyword)
    await page.click("button:has-text('清空')");
    await page.fill('[aria-label="追加批量同步关键词"]', "TPS62160");
    await page.waitForSelector("button:has-text('开始批量同步（约 1 关键词）')", { timeout: 5000 });
    // remember the previously displayed job (if any) so we wait for the NEW job to complete
    const prevJobId = await page.evaluate(() => {
      const bar = document.querySelector('[role="progressbar"]');
      const card = bar ? bar.closest("div.rounded-lg") : null;
      const m = card ? (card.innerText || "").match(/\d{8}-\d{6}-[0-9a-f]{6}/) : null;
      return m ? m[0] : "";
    });
    await page.click("button:has-text('开始批量同步')");
    await page.waitForFunction(
      (prev) => {
        const bar = document.querySelector('[role="progressbar"]');
        if (!bar) return false;
        const card = bar.closest("div.rounded-lg");
        const txt = card ? card.innerText || "" : "";
        const m = txt.match(/\d{8}-\d{6}-[0-9a-f]{6}/);
        return Boolean(m) && m[0] !== prev && /完成 1\/1 个关键词页/.test(txt) && Number(bar.getAttribute("aria-valuenow")) === 100;
      },
      prevJobId,
      { timeout: 180000 },
    );
    await page.waitForTimeout(600);
    await page.locator('[role="progressbar"]').first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    const jobText = await page.locator('[role="progressbar"]').first().locator("xpath=ancestor::div[contains(@class,'rounded-lg')][1]").innerText();
    log("job summary:", jobText.replace(/\s+/g, " ").slice(0, 240));
    assert(/完成 1\/1 个关键词页/.test(jobText), "job card should show the completed job message");
    assert(/新增 \+/.test(jobText) && /本地库/.test(jobText), "job card should show counters and library size");
    await shot(page, "23-library-batch-job.png");

    const stats = await (await fetch(`${API_BASE}/library/stats`)).json();
    log("library total after job:", stats.total);
    assert(stats.total >= 44, "library should contain the newly synced parts");

    assert(pageErrors.length === 0, `page errors: ${pageErrors.join(" | ")}`);
    log("ALL PASSED");
    // write result marker
    fs.writeFileSync(path.join(SHOT_DIR, ".v2-result.json"), JSON.stringify({ ok: true, project_id: project.id, total: stats.total }));
  } catch (err) {
    await shot(page, "99-v2-failure.png").catch(() => {});
    console.error("[studio-v2-e2e] FAILED:", err);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();

/* eslint-disable */
/**
 * Playwright E2E for the full-catalog enumeration panel (port 8010):
 *   - open library tab, verify remote catalog size / API window / cursor display
 *   - start a real, rate-limited official-API enumeration job (bounded pages)
 *   - poll progress in the UI, capture the completed job card
 *   - assert the local mirror actually grew
 *
 * Run: NODE_PATH=<node workspace node_modules> node scripts/e2e_catalog.cjs
 * Optional: STUDIO_ENUM_PAGES=5 STUDIO_ENUM_SIZE=100 STUDIO_ENUM_RESET=0
 */

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright-core");

const API_BASE = process.env.STUDIO_API_BASE || "http://127.0.0.1:8010/api/studio";
const BASE_URL = process.env.STUDIO_BASE_URL || "http://127.0.0.1:8010/studio";
const SHOT_DIR = path.resolve(__dirname, "..", "screenshots", "studio");
const CHROME_PATH =
  process.env.CHROME_PATH || "C:/Users/appler/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe";
const PAGES = Number(process.env.STUDIO_ENUM_PAGES || 10);
const PAGE_SIZE = Number(process.env.STUDIO_ENUM_SIZE || 100);
const RESET = process.env.STUDIO_ENUM_RESET === "1";

fs.mkdirSync(SHOT_DIR, { recursive: true });

function log(...args) {
  console.log("[catalog-e2e]", ...args);
}
function assert(cond, msg) {
  if (!cond) throw new Error(`ASSERTION FAILED: ${msg}`);
}
async function shot(page, name) {
  const file = path.join(SHOT_DIR, name);
  await page.screenshot({ path: file, fullPage: false });
  log("saved", path.relative(process.cwd(), file));
}

(async () => {
  const before = await (await fetch(`${API_BASE}/library/catalog-status`)).json();
  log("before:", { remote: before.remote_total, local: before.local_total, cursor: before.cursor });

  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--disable-dev-shm-usage"],
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: "zh-CN" });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));

  try {
    await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("role=tab[name=/元件库/]", { timeout: 20000 });
    await page.click("role=tab[name=/元件库/]");
    await page.waitForSelector("text=全库枚举 · 官方接口分页持续补全", { timeout: 20000 });
    await page.waitForFunction(() => /官方目录/.test(document.body.innerText), { timeout: 30000 });
    await page.locator("text=全库枚举 · 官方接口分页持续补全").scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    await shot(page, "24-catalog-enumeration-panel.png");

    const panelText = await page.locator('[aria-label="枚举范围"]').locator("xpath=ancestor::div[contains(@class,'rounded-xl')][1]").innerText();
    log("panel:", panelText.replace(/\s+/g, " ").slice(0, 320));
    assert(/官方目录/.test(panelText) && /单组查询上限/.test(panelText), "catalog status line missing");
    assert(/断点续传/.test(panelText) && /不做整站爬取/.test(panelText), "compliance notice missing");

    // start a bounded real job through the UI
    await page.selectOption('[aria-label="本次枚举页数"]', String(PAGES));
    await page.selectOption('[aria-label="每页枚举条数"]', String(PAGE_SIZE));
    if (RESET) {
      await page.click("button:has-text('从头开始')");
    }
    await page.click(`button:has-text('开始枚举（${PAGES} 页 × ${PAGE_SIZE} 条）')`);
    await page.waitForSelector("text=已枚举", { timeout: 60000 });
    await page.waitForFunction(
      (prevLocal) => {
        const txt = document.body.innerText;
        const m = txt.match(/已枚举 (\d+)\/(\d+) 页/);
        if (!m || Number(m[1]) !== Number(m[2])) return false;
        const local = txt.match(/本地库\s*(\d+)/);
        return Boolean(local) && Number(local[1]) > prevLocal;
      },
      before.local_total,
      { timeout: 180000 },
    );
    await page.waitForTimeout(700);
    await page.locator("text=已枚举").first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(400);
    await shot(page, "25-catalog-enumeration-job.png");

    const after = await (await fetch(`${API_BASE}/library/catalog-status`)).json();
    log("after:", { remote: after.remote_total, local: after.local_total, official: after.official_footprints, cursor: after.cursor });
    assert(after.local_total > before.local_total, `local mirror should grow (${before.local_total} -> ${after.local_total})`);
    assert(after.cursor.page && after.cursor.page > 1, "cursor should advance past page 1");
    const jobs = await (await fetch(`${API_BASE}/library/jobs?limit=5`)).json();
    const job = jobs.items.find((j) => j.kind === "enumerate");
    assert(job && job.status === "done", "enumeration job should complete");
    log("job:", { id: job.id, done: job.done_steps, added: job.added, skipped: job.skipped, message: job.message });
    assert(job.added > 0, "job should add real components");
    assert(errors.length === 0, `page errors: ${errors.join(" | ")}`);
    log("ALL PASSED");
  } catch (err) {
    await shot(page, "99-catalog-failure.png").catch(() => {});
    log("FAILED:", err.message);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();

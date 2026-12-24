/* eslint-disable */
/**
 * Playwright E2E for: template-free examples, separated PCB model / 3D model /
 * PCB 3D preview mode, and the PCB video panel.
 *
 * Run:
 *   NODE_PATH=<node_modules dir with playwright-core> node scripts/e2e_new_features.cjs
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
const log = (...a) => console.log("[new-features-e2e]", ...a);
function assert(cond, msg) { if (!cond) throw new Error(`ASSERTION FAILED: ${msg}`); }
async function shot(page, name) {
  const file = path.join(SHOT_DIR, name);
  await page.screenshot({ path: file, fullPage: false });
  log("saved", path.relative(process.cwd(), file));
}

(async () => {
  const examples = await (await fetch(`${API_BASE}/examples`)).json();
  assert(examples.total === 3, "three examples exist");
  assert(examples.items.every((e) => e.template_free), "all examples are template-free");
  log("examples:", examples.items.map((e) => `${e.id}=${e.project_id}`).join(", "));

  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--disable-dev-shm-usage"],
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: "zh-CN" });
  const page = await context.newPage();
  await page.goto(BASE_URL, { waitUntil: "networkidle", timeout: 60000 });

  // Verify the three separated views exist as tabs.
  for (const name of ["PCB 模型", "3D 模型", "PCB 3D 预览", "PCB 视频"]) {
    assert(await page.getByRole("tab", { name: new RegExp(name) }).count() > 0, `tab ${name} exists`);
  }
  log("tabs verified: PCB 模型 / 3D 模型 / PCB 3D 预览 / PCB 视频");
  await shot(page, "30-tab-layout-separated.png");

  // Open the first generated example instance from the examples panel.
  const openBtn = page.getByRole("button", { name: "打开实例" }).first();
  await openBtn.click();
  await page.waitForTimeout(2500);
  assert(await page.getByTestId("board-2d-svg").count() > 0, "PCB model 2D board renders for example project");
  log("opened example project; PCB model renders");
  await shot(page, "31-pcb-model-from-example.png");

  // PCB 3D preview mode
  await page.getByRole("tab", { name: /PCB 3D 预览/ }).click();
  await page.waitForTimeout(2000);
  assert(await page.getByText("PCB 3D 预览模式").count() > 0, "PCB 3D preview banner shown");
  log("PCB 3D preview mode opens");
  await shot(page, "32-pcb-3d-preview-mode.png");

  // Independent 3D model
  await page.getByRole("tab", { name: /^3D 模型/ }).click();
  await page.waitForTimeout(2000);
  assert(await page.getByText("3D 模型 · 独立网格文件").count() > 0, "3D model panel shown");
  log("independent 3D model panel opens");
  await shot(page, "33-independent-3d-model.png");

  // PCB video: generate a fresh assembly clip and verify player.
  await page.getByRole("tab", { name: /PCB 视频/ }).click();
  await page.waitForTimeout(800);
  const genBtn = page.getByRole("button", { name: /生成装配演示视频/ });
  assert(await genBtn.count() > 0, "generate video button exists");
  await genBtn.click();
  await page.waitForSelector("video", { timeout: 60000 });
  await page.waitForTimeout(1200);
  const videoSrc = await page.locator("video").getAttribute("src");
  assert(videoSrc && videoSrc.includes("/download/video-"), "video player points to generated mp4");
  log("video generated and player shown:", videoSrc);
  await shot(page, "34-pcb-video-player.png");

  // Validate the mp4 download endpoint returns bytes.
  const pid = examples.items[0].project_id;
  const res = await fetch(`${API_BASE}/projects/${pid}/download/video-assembly`);
  assert(res.status === 200 && Number(res.headers.get("content-length") || 0) > 1000, "mp4 endpoint returns bytes");
  log("mp4 download endpoint OK", res.headers.get("content-length"), "bytes");

  await browser.close();
  log("ALL NEW-FEATURE E2E CHECKS PASSED");
})().catch((err) => {
  console.error("[new-features-e2e] FAILED:", err);
  process.exit(1);
});

/* eslint-disable */
/**
 * Playwright E2E for Hardware Agent Studio (PCB Studio, port 8010).
 *
 * Flow: prompt -> 3D PCB model -> 2D routing (net highlight / layers) -> reroute
 *       -> DRC -> BOM -> library mirror (search / detail) -> 嘉立创 CLI package + action
 *       -> downloads. Saves screenshots to screenshots/studio/.
 *
 * Run: NODE_PATH=<node workspace node_modules> node scripts/e2e_studio.cjs
 */

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright-core");

const BASE_URL = process.env.STUDIO_BASE_URL || "http://127.0.0.1:8010/studio";
const SHOT_DIR = path.resolve(__dirname, "..", "screenshots", "studio");
const CHROME_PATH =
  process.env.CHROME_PATH || "C:/Users/appler/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe";

fs.mkdirSync(SHOT_DIR, { recursive: true });

function log(...args) {
  console.log("[studio-e2e]", ...args);
}

function assert(condition, message) {
  if (!condition) throw new Error(`ASSERTION FAILED: ${message}`);
}

async function shot(page, name) {
  const file = path.join(SHOT_DIR, name);
  await page.screenshot({ path: file, fullPage: false });
  log("saved", path.relative(process.cwd(), file));
}

async function waitIdle(page, timeout = 90000) {
  // generation / reroute finished when the primary buttons are no longer disabled by busy state
  await page.waitForFunction(
    () => {
      const btns = Array.from(document.querySelectorAll("button"));
      const gen = btns.find((b) => /生成 PCB 3D 模型|正在生成/.test(b.textContent || ""));
      const reroute = btns.find((b) => /重新布线/.test(b.textContent || ""));
      const genBusy = gen ? /正在生成/.test(gen.textContent || "") : false;
      const rerouteBusy = reroute ? /重新布线中/.test(reroute.textContent || "") : false;
      return !genBusy && !rerouteBusy;
    },
    { timeout },
  );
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
    if (m.type() === "error") pageErrors.push("console: " + m.text());
  });

  try {
    // ---------------------------------------------------------------- initial
    await page.goto(BASE_URL, { waitUntil: "domcontentloaded" });
    await page.waitForSelector("text=Hardware Agent Studio · PCB 板级设计工作台", { timeout: 20000 });
    await page.waitForFunction(() => /官方封装\s*\d+/.test(document.body.innerText), { timeout: 15000 });
    await page.waitForTimeout(500);
    await shot(page, "01-initial.png");
    const initialText = await page.innerText("body");
    assert(initialText.includes("生成 PCB 3D 模型 + 自动布线"), "generate button missing");
    assert(initialText.includes("嘉立创EDA/EasyEDA官方库"), "attribution missing");
    assert(!/付款|立即支付|自动下单/.test(initialText.replace(/不提供付款 \/ 自动下单能力/g, "")), "must not offer payment actions");

    // ---------------------------------------------------------------- generate (fast strategy prompt)
    const promptText = "60x45mm 两层蓝色板，STM32F103 + AHT20 温湿度传感器 + BH1750 光照传感器，2 颗 LED，带 SWD，快速布线";
    await page.fill("textarea", promptText);
    await page.click("button:has-text('生成 PCB 3D 模型 + 自动布线')");
    log("generation started");
    await page.waitForSelector("text=解析自然语言指令 → 硬件规格", { timeout: 30000 });
    await waitIdle(page);
    log("generation finished");

    // ---------------------------------------------------------------- 3D model
    await page.waitForSelector("[data-testid=board-3d-canvas]", { timeout: 15000 });
    const hasWebglFallback = (await page.locator("text=3D 视图不可用").count()) > 0;
    log("webgl fallback shown?", hasWebglFallback);
    await page.waitForTimeout(900);
    await shot(page, "02-3d-iso.png");

    await page.click("button:has-text('俯视')");
    await page.waitForTimeout(600);
    await shot(page, "03-3d-top.png");

    await page.click("button:has-text('底视')");
    await page.waitForTimeout(600);
    await shot(page, "04-3d-bottom.png");

    await page.click("button:has-text('轴测')");
    await page.waitForTimeout(400);

    // toggle component bodies off to show bare PCB + routing
    await page.click("button:has-text('元件体')");
    await page.waitForTimeout(400);
    await shot(page, "05-3d-substrate-traces.png");
    await page.click("button:has-text('元件体')");

    // ---------------------------------------------------------------- 2D layout
    await page.click("role=tab[name=/2D 布线/]");
    await page.waitForSelector("[data-testid=board-2d-svg]", { timeout: 10000 });
    await page.waitForTimeout(500);
    await shot(page, "06-2d-layout.png");
    const svgText = await page.innerText("main");
    assert(/顶层走线 \d+ 段/.test(svgText) && /底层走线 \d+ 段/.test(svgText), "2D legend missing");
    assert(/过孔 \d+/.test(svgText), "2D via count missing");

    // net highlight: choose +3V3 if available
    const netOptions = await page.locator("select[aria-label='网络高亮'] option").allTextContents();
    log("net options", netOptions.length, netOptions.slice(0, 4).join(" | "));
    const targetNet = netOptions.find((t) => t.startsWith("+3V3")) || netOptions.find((t) => t.startsWith("GND")) || netOptions[1];
    const netValue = targetNet.split(" ")[0];
    await page.selectOption("select[aria-label='网络高亮']", netValue);
    await page.waitForTimeout(500);
    await shot(page, "07-2d-net-highlight.png");
    assert((await page.innerText("main")).includes("高亮网络"), "net highlight banner missing");
    await page.click("button:has-text('清除')");

    // layer filter top-only
    await page.click("button:has-text('顶层')");
    await page.waitForTimeout(400);
    await shot(page, "08-2d-top-layer.png");
    await page.click("button:has-text('全部层')");

    // reroute with chamfer off then on (fast strategy)
    const before = await page.innerText("main");
    await page.click("button:has-text('45° 倒角')");
    await page.click("button:has-text('重新布线')");
    await page.waitForFunction(() => /重新布线中/.test(document.body.innerText), { timeout: 10000 }).catch(() => undefined);
    await waitIdle(page);
    await page.waitForTimeout(500);
    const after = await page.innerText("main");
    assert(after.includes("r2"), "reroute should bump project revision to r2");
    const rerouteInfo = (await page.innerText("main")).match(/当前：[^\n]+/);
    log("reroute info:", rerouteInfo ? rerouteInfo[0] : "(none)");
    assert(/倒角|重新布线覆盖|45° 倒角/.test(after) || before !== after, "reroute produced no visible change");
    await shot(page, "09-2d-rerouted.png");

    // ---------------------------------------------------------------- DRC
    await page.click("role=tab[name=/^DRC/]");
    await page.waitForTimeout(500);
    const drcText = await page.innerText("main");
    assert(drcText.includes("几何违规"), "DRC panel missing");
    assert(/几何违规\s*0|几何通过/.test(drcText), "expected zero geometry violations from the router");
    await shot(page, "10-drc.png");

    // ---------------------------------------------------------------- BOM
    await page.click("role=tab[name='BOM']");
    await page.waitForTimeout(500);
    const bomText = await page.innerText("main");
    assert(bomText.includes("C8734") && bomText.includes("STM32F103C8T6"), "BOM should include the MCU with LCSC code");
    assert(bomText.includes("C2757850"), "BOM should include the AHT20 sensor");
    await shot(page, "11-bom.png");

    // ---------------------------------------------------------------- library
    await page.click("role=tab[name='元件库']");
    await page.waitForSelector("text=本地库元件", { timeout: 10000 });
    await page.waitForFunction(() => document.querySelectorAll("button .bg-accent-soft").length > 0, { timeout: 10000 });
    await page.waitForTimeout(600);
    await shot(page, "12-library.png");
    const libText = await page.innerText("main");
    assert(libText.includes("嘉立创EDA/EasyEDA官方库 · 本地镜像"), "library attribution badge missing");
    assert(/共\s*41\s*个元件/.test(libText), "library total should be 41 seeded parts");

    // search
    await page.fill("input[placeholder*='搜索料号']", "STM32F103");
    await page.waitForFunction(() => /共\s*1\s*个元件/.test(document.body.innerText), { timeout: 10000 });
    await page.waitForTimeout(300);
    await page.click("button:has-text('C8734')");
    await page.waitForSelector("role=dialog", { timeout: 10000 });
    await page.waitForTimeout(900);
    const dialogText = await page.innerText("role=dialog");
    assert(dialogText.includes("原理图符号") && dialogText.includes("封装焊盘预览"), "library detail dialog sections missing");
    assert(dialogText.includes("来源声明") && dialogText.includes("嘉立创EDA/EasyEDA官方库"), "detail attribution missing");
    assert(dialogText.includes("STM32F103C8T6") && dialogText.includes("LQFP-48"), "detail should show the STM32 official part");
    const symInfo = await page.evaluate(() => {
      const img = document.querySelector("[role=dialog] img[alt*='原理图符号']");
      return img ? { w: img.naturalWidth, h: img.naturalHeight, alt: img.alt } : null;
    });
    log("symbol image:", JSON.stringify(symInfo));
    assert(symInfo && symInfo.w > 10, "official symbol SVG should render as an image");
    await shot(page, "13-library-detail.png");
    await page.click("role=dialog >> button[aria-label='关闭']");
    await page.waitForTimeout(200);
    await page.fill("input[placeholder*='搜索料号']", "");
    await page.waitForFunction(() => /共\s*41\s*个元件/.test(document.body.innerText), { timeout: 10000 });

    // ---------------------------------------------------------------- CLI bridge
    await page.click("role=tab[name=/嘉立创 CLI/]");
    await page.waitForSelector("text=嘉立创 CLI 桥接状态", { timeout: 10000 });
    await page.waitForSelector("text=jlc-cli project create", { timeout: 10000 }).catch(() => undefined);
    await page.waitForTimeout(500);
    const cliBefore = await page.innerText("main");
    assert(cliBefore.includes("嘉立创 CLI 桥接状态"), "CLI status section missing");

    await page.click("button:has-text('生成嘉立创工程包')");
    await page.waitForSelector("text=jlc_project.json", { timeout: 30000 });
    await page.waitForFunction(() => /文件（\d+）/.test(document.body.innerText), { timeout: 30000 });
    await page.waitForTimeout(700);
    const cliText = await page.innerText("main");
    assert(cliText.includes("jlc_create_project.bat"), "package should contain the bat script");
    assert(cliText.includes("gerber.zip") && cliText.includes("board_3d.stl"), "package should contain gerber + stl");
    assert(cliText.includes("在嘉立创里面建工程"), "import steps heading missing");
    await page.locator("text=本地工程包（可导入嘉立创EDA专业版）").scrollIntoViewIfNeeded();
    await page.waitForTimeout(400);
    await shot(page, "14-cli-package.png");

    // run action (no CLI credentials on this machine -> honest command-only result)
    await page.locator("button", { hasText: /^在嘉立创创建工程$/ }).last().click();
    await page.waitForSelector("text=未实际执行", { timeout: 15000 });
    await page.locator("text=未实际执行").first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    await shot(page, "15-cli-action.png");
    const actionText = await page.innerText("main");
    assert(actionText.includes("未实际执行"), "command-only execution result missing");

    // ---------------------------------------------------------------- export
    await page.click("role=tab[name='导出下载']");
    await page.waitForSelector("text=全部产物一键下载", { timeout: 10000 });
    await page.waitForTimeout(400);
    await shot(page, "16-export.png");
    const expText = await page.innerText("main");
    assert(expText.includes("3D 模型 · STL") && expText.includes("制造文件包"), "export artifacts missing");

    // verify a download link works (STL)
    const stlHref = await page.getAttribute("a[href$='/download/model.stl']", "href");
    assert(stlHref && stlHref.includes("/download/model.stl"), "STL download link missing");
    const stlResp = await context.request.get(new URL(stlHref, BASE_URL).toString());
    assert(stlResp.ok(), `STL download failed: ${stlResp.status()}`);
    const stlBuf = await stlResp.body();
    assert(stlBuf.length > 5000, "STL body unexpectedly small");
    log("STL download ok:", stlBuf.length, "bytes");

    // ---------------------------------------------------------------- errors summary
    const realErrors = pageErrors.filter((e) => !/favicon|Failed to load resource: the server responded with a status of 404/.test(e));
    if (realErrors.length) {
      log("page errors:", realErrors.slice(0, 10).join("\n  "));
    } else {
      log("no page errors");
    }
    log("ALL ASSERTIONS PASSED");
  } catch (err) {
    try {
      await shot(page, "99-failure.png");
    } catch (_) {}
    console.error("[studio-e2e] FAILED:", err);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();

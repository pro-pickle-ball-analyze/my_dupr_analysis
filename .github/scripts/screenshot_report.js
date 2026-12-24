// 用無頭瀏覽器開啟本地 HTML 或線上網址，逐頁籤、逐裝置寬度截圖，並記錄 HTTP 狀態、JS 錯誤與版面溢出。
// 用法：node screenshot_report.js <report.html | https://...> <輸出資料夾>
// 環境變數 BROWSER_CHANNEL：使用系統已安裝的瀏覽器（例如 chrome）。
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");
const { chromium } = require("playwright");

const [, , target, outDir] = process.argv;
if (!target || !outDir) {
  console.error("usage: node screenshot_report.js <report.html | url> <outDir>");
  process.exit(2);
}

const targetUrl = /^https?:\/\//i.test(target) ? target : pathToFileURL(path.resolve(target)).href;
const VIEWPORTS = { desktop: { width: 1300, height: 900 }, mobile: { width: 390, height: 844 } };

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || undefined });
  const results = [];
  for (const [device, viewport] of Object.entries(VIEWPORTS)) {
    const page = await browser.newPage({ viewport });
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("console", m => m.type() === "error" && errors.push(m.text()));
    const response = await page.goto(targetUrl, { waitUntil: "networkidle" });
    const httpStatus = response ? response.status() : null;
    const tabs = await page.$$eval("#tabs button", bs => bs.map(b => b.dataset.tab));
    for (const tab of tabs) {
      await page.click(`#tabs button[data-tab="${tab}"]`);
      const file = `${device}-${tab}.png`;
      await page.screenshot({ path: path.join(outDir, file), fullPage: true });
      const layout = await page.evaluate(() => {
        const banner = document.getElementById("demoBanner");
        return {
          title: document.title,
          demoBannerVisible: Boolean(banner && getComputedStyle(banner).display !== "none"),
          // 整頁出現水平捲軸
          pageOverflowPx: document.documentElement.scrollWidth - innerWidth,
          // 表格比容器寬多少（> 0 表示需要左右捲動或被裁切）
          tables: [...document.querySelectorAll(".tab.active table")].map(t => ({
            id: t.id || t.parentElement.id,
            headers: [...t.querySelectorAll("th")].map(th => th.innerText.trim()),
            overflowPx: t.scrollWidth - t.parentElement.clientWidth,
          })),
        };
      });
      results.push({ file, device, tab, url: targetUrl, httpStatus, errors: [...errors], ...layout });
    }
    await page.close();
  }
  await browser.close();
  fs.writeFileSync(path.join(outDir, "results.json"), JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results, null, 2));
})().catch(e => { console.error(e); process.exit(1); });

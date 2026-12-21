// Screenshots of the web app against apps/mobile/e2e/fake_core.py, in the system Chrome (Playwright is not installed).
//   node e2e/shoot.mjs <role> <screen> <out.png> [width] [height]
// role: owner | partner | flatmate | guest. screen is the sidebar button's name. FAKE DATA ONLY.
import { chromium } from "playwright-core";

const [role = "owner", screen = "Chat", out = "/tmp/web.png", w = "1440", h = "900"] = process.argv.slice(2);
const NAMES = { owner: "Arnav", partner: "Priya", flatmate: "Marco", guest: "Jess" };
const browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" });
const page = await browser.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 2 });
if (screen !== "picker") await page.addInitScript(([r, n]) => sessionStorage.setItem("yeti.dev-user", JSON.stringify({ role: r, name: n })), [role, NAMES[role]]);
await page.goto(process.env.WEB ?? "http://localhost:3100");
if (screen === "picker") {
  await page.getByRole("button", { name: /Arnav/ }).waitFor();
} else {
  if (screen !== "Chat") {
    if ((+w) < 900) await page.getByRole("button", { name: "Menu" }).click();
    await page.getByRole("button", { name: new RegExp(`^${screen}`) }).click();
  }
  await page.waitForTimeout(1200);
}
await page.screenshot({ path: out });
await browser.close();

// Screenshots of the web app against the real dev core (e2e/dev_core.py), in the system Chrome (Playwright is not installed).
//   node e2e/shoot.mjs <role> <out-dir> <prefix> <width> <screen...>      e.g. owner /tmp cur- 1440 Today Lists
// role: owner | partner | flatmate | guest. A screen is the sidebar button's name, or "picker"; "Chat:Search"
// then opens the conversation whose first words are "Search"; "Chat+words" sends them and shoots mid-reply. FAKE DATA ONLY.
import { chromium } from "playwright-core";

const [role, dir, prefix, w, ...screens] = process.argv.slice(2);
const NAMES = { owner: "Arnav", partner: "Priya", flatmate: "Marco", guest: "Jess" };
const browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" });
for (const wanted of screens) {
  const [shown, send] = wanted.split("+");
  const [screen, then] = shown.split(":");
  const page = await browser.newPage({ viewport: { width: +w, height: 900 }, deviceScaleFactor: 2 });
  if (screen !== "picker") await page.addInitScript(([r, n]) => sessionStorage.setItem("yeti.dev-user", JSON.stringify({ role: r, name: n })), [role, NAMES[role]]);
  page.on("requestfailed", (r) => r.url().includes(":8000") && !r.url().includes("/events") && console.log(`${screen}: failed ${r.method()} ${r.url()}`));
  page.on("response", (r) => r.status() >= 400 && console.log(`${screen}: ${r.status()} ${r.url()}`));
  await page.goto(process.env.WEB ?? "http://localhost:3000");
  if (screen === "picker") await page.getByRole("button", { name: /Arnav/ }).waitFor();
  else {
    if (screen !== "Chat") {
      if (+w < 900) await page.getByRole("button", { name: "Menu" }).click();
      await page.getByRole("button", { name: new RegExp(`^${screen}`) }).click();
    }
    await page.waitForTimeout(1200);
    if (send) {
      await page.getByRole("textbox", { name: "Message" }).fill(send);
      await page.keyboard.press("Enter");
      await page.waitForTimeout(1500);
    }
    if (then) {
      await page.getByRole("button", { name: new RegExp(`^${then}`) }).first().click(); // newest first
      await page.waitForTimeout(1200);
    }
  }
  // As tall as the page, so the sticky sidebar is drawn to the bottom (fullPage would cut it).
  await page.setViewportSize({ width: +w, height: Math.max(900, await page.evaluate(() => document.body.scrollHeight)) });
  await page.screenshot({ path: `${dir}/${prefix}${screen.toLowerCase().replace(/\W+/g, "-")}${send ? "-live" : ""}.png` });
  await page.close();
}
await browser.close();

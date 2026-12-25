// Signs in to the production build with the test issuer and walks the app, failing on any CSP
// violation. Needs: core with YETI_DEV_LOGIN off, `uv run python -m tests.idp`, and `next start` with
// OIDC_ISSUER_URL set. Chrome's virtual authenticator stands in for Touch ID. FAKE DATA ONLY.
import { chromium } from "playwright-core";

const WEB = process.env.WEB ?? "http://localhost:3000";
const browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
const problems = [];
page.on("console", (m) => (m.type() === "error" || /Content Security Policy/i.test(m.text())) && problems.push(`${m.text()} ${m.location().url}`));
// the only expected refusals: no favicon, and the made-up invite
const expected = (p) => /status of 404.*(favicon\.ico|\/v1\/join)$/.test(p);
page.on("pageerror", (e) => problems.push(e.message));
await page.addInitScript(() => document.addEventListener("securitypolicyviolation", (e) => console.error(`Content Security Policy: ${e.violatedDirective} ${e.blockedURI}`)));
const cdp = await page.context().newCDPSession(page);
await cdp.send("WebAuthn.enable");
await cdp.send("WebAuthn.addVirtualAuthenticator", { options: { protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } });
const step = (name) => console.log("ok:", name);
const nav = (name) => page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: new RegExp(`^${name}`) }).click();

await page.goto(WEB);
await page.getByRole("button", { name: "Sign in" }).click();
await page.getByRole("link", { name: /owner/i }).click();
await page.getByRole("textbox", { name: "Message" }).waitFor();
step("signed in");
const kept = await page.evaluate(() => ({ session: Object.keys(sessionStorage), local: localStorage.length, cookie: document.cookie, value: sessionStorage.getItem("yeti.session") }));
console.log("storage:", kept.session.join(","), "| localStorage", kept.local, "| cookie", JSON.stringify(kept.cookie), "| saved keys", Object.keys(JSON.parse(kept.value)).join(","));

await nav("Approvals");
const register = page.getByRole("button", { name: /Register this browser/ });
await register.or(page.getByText("Passkey registered")).first().waitFor();
if (await register.isVisible()) {
  await register.click();
  await page.getByText("This browser is registered.").waitFor();
  step("passkey added");
}
for (const screen of ["Today", "Home", "Media", "Wardrobe"]) {
  await nav(screen);
  await page.waitForTimeout(800);
}
await page.getByRole("button", { name: /^Settings/ }).click();
await page.getByRole("button", { name: /Remove passkey/ }).first().waitFor();
step("screens opened");
await page.reload();
await page.getByRole("textbox", { name: "Message" }).waitFor();
step("reload keeps the sign-in");
await page.getByRole("button", { name: "Sign out" }).click();
await page.getByRole("button", { name: "Sign in" }).waitFor();
console.log("after sign out:", JSON.stringify(await page.evaluate(() => Object.keys(sessionStorage))));

await page.goto(`${WEB}/join#not-a-real-invite`);
await page.getByRole("button", { name: "Join" }).click();
await page.getByRole("link", { name: /guest/i }).click();
console.log("join says:", await page.getByRole("status").textContent());

const bad = problems.filter((p) => !expected(p));
console.log(bad.length ? `PROBLEMS:\n${bad.join("\n")}` : "no console errors and no CSP violations");
await browser.close();
process.exit(bad.length ? 1 : 0);

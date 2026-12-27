import "@yeti/design-tokens/tokens.css";
import "@fontsource/sora/600.css";
import "@fontsource/sora/700.css";
import "@fontsource/geist-sans/400.css";
import "@fontsource/geist-sans/500.css";
import "@fontsource/geist-sans/600.css";
import "@fontsource/geist-mono/400.css";
import "./globals.css";

export const metadata = { title: "YETI" };

// every page is rendered per request, so its scripts can carry that request's nonce (src/proxy.ts)
export const dynamic = "force-dynamic";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

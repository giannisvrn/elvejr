import type { Metadata, Viewport } from "next";
import { Red_Hat_Display, Red_Hat_Text } from "next/font/google";
import Link from "next/link";
import Nav from "@/components/Nav";
import { REPO } from "@/lib/github";
import "./globals.css";

const display = Red_Hat_Display({ subsets: ["latin"], weight: ["700", "800"], variable: "--font-display" });
const text = Red_Hat_Text({ subsets: ["latin"], weight: ["400", "500", "600"], variable: "--font-text" });

export const metadata: Metadata = {
  title: { default: "Elvejr: when is electricity cleanest in Copenhagen?", template: "%s · Elvejr" },
  description:
    "CO₂ intensity of Copenhagen's electricity, hour by hour for today and tomorrow, and the cleanest time to run the dishwasher, the laundry or the car charger.",
  openGraph: { title: "Elvejr", description: "A weather forecast for Danish electricity.", type: "website" },
};

export const viewport: Viewport = { themeColor: "#0b1433" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${text.variable}`}>
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <header className="band">
          <div className="wrap">
            <Link href="/" className="brand" aria-label="Elvejr, home">
              <i aria-hidden="true">
                <b style={{ background: "var(--c1)" }} />
                <b style={{ background: "var(--c2)" }} />
                <b style={{ background: "var(--c3)" }} />
                <b style={{ background: "var(--c4)" }} />
              </i>
              Elvejr
            </Link>
            <Nav />
          </div>
        </header>
        <main id="main">{children}</main>
        <footer className="band">
          <div className="wrap">
            <span>
              Data: Energi Data Service by Energinet (CC BY 4.0). Built on free tiers by Giannis Vryonis.
            </span>
            <a href={`https://github.com/${REPO}`}>Source on GitHub</a>
          </div>
        </footer>
      </body>
    </html>
  );
}

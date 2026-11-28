import type { Metadata, Viewport } from "next";
import "@fontsource-variable/archivo/standard.css";
import "katex/dist/katex.min.css";
import "leaflet/dist/leaflet.css";
import "./globals.css";
import { LocationProvider } from "@/lib/location";
import { ScaleProvider } from "@/lib/scale";
import TopBar from "@/components/TopBar";
import Footer from "@/components/Footer";

export const metadata: Metadata = {
  title: "Causal Air Apportionment",
  description: "Where does the PM2.5 in your city come from? Live air quality, source screening, and causal machine learning.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#e9eef1" },
    { media: "(prefers-color-scheme: dark)", color: "#0e1620" },
  ],
};

const themeScript = `try{var t=localStorage.getItem("caa.theme");if(t)document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <ScaleProvider>
        <LocationProvider>
          <a className="sr-only" href="#main">Skip to content</a>
          <TopBar />
          <main id="main">{children}</main>
          <Footer />
        </LocationProvider>
        </ScaleProvider>
      </body>
    </html>
  );
}

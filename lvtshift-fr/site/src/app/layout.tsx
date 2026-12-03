import "./globals.css";
import type { ReactNode } from "react";
import { EB_Garamond, Source_Serif_4 } from "next/font/google";
import Identity from "@/components/Identity";
import Nav from "@/components/Nav";
import Footer from "@/components/Footer";
import FeedbackWidget from "@/components/FeedbackWidget";

const garamond = EB_Garamond({
  subsets: ["latin", "latin-ext"],
  variable: "--font-display",
  display: "swap",
  weight: ["400", "500", "600"],
  style: ["normal", "italic"],
});

const sourceSerif = Source_Serif_4({
  subsets: ["latin", "latin-ext"],
  variable: "--font-body",
  display: "swap",
  weight: ["300", "400", "600"],
  style: ["normal", "italic"],
});

const DESCRIPTION =
  "Modélisation d'une taxe sur la valeur du terrain nu (TVTN) en France — Récompenser le travail, décourager la rente.";

export const metadata = {
  title: "Pour une terre productive",
  description: DESCRIPTION,
  // Link previews (messaging apps, social networks) had nothing to show.
  openGraph: {
    title: "Pour une terre productive",
    description: DESCRIPTION,
    siteName: "Pour une terre productive",
    locale: "fr_FR",
    type: "website",
  },
  twitter: { card: "summary", title: "Pour une terre productive", description: DESCRIPTION },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="fr"
      className={`${garamond.variable} ${sourceSerif.variable}`}
    >
      <body className="min-h-screen flex flex-col bg-creme text-encre">
        <header>
          <Identity />
          <Nav />
        </header>
        <main className="flex-1">{children}</main>
        <Footer />
        <FeedbackWidget />
      </body>
    </html>
  );
}

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Live AI Receptionist Demo for Your Business",
  description:
    "Paste your website and talk to an AI receptionist built from your business - voice only, 15 minutes, no signup or phone number.",
  alternates: { canonical: "/demo" },
  openGraph: {
    title: "Hear your business answer the phone | VedaVoice Demo",
    description:
      "Paste your website, tune four settings, and talk to a live AI receptionist for 15 minutes.",
    type: "website",
  },
};

export default function DemoLayout({ children }: { children: React.ReactNode }) {
  return children;
}

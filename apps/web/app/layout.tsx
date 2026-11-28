import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "FinShield AI", template: "%s | FinShield AI" },
  description: "Independent financial risk intelligence for fraud, cyber risk, and compliance.",
  icons: { icon: "/favicon.svg" },
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

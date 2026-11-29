import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { ThemeProvider } from "next-themes";
import "./globals.css";
import OfflineGate from "@/components/OfflineGate";
const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
export const metadata: Metadata = { title: "Glyco. — Diabetic Assistant", description: "Trusted information for better diabetes care." };
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={inter.variable}>
      <body><ThemeProvider attribute="class" defaultTheme="system" enableSystem>{children}<OfflineGate /></ThemeProvider></body>
    </html>
  );
}

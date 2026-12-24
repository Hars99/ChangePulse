import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ChangePulse",
  description: "Engineering knowledge reliability status",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

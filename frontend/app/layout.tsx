import type { Metadata } from "next";
import { Providers } from "./providers";
import { Shell } from "@/components/shell";
import "./globals.css";

export const metadata: Metadata = { title: "Wegram", description: "微信协议管理台" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}

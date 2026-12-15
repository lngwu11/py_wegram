import type { NextConfig } from "next";

const exporting = process.env.NEXT_EXPORT === "1" || process.env.CI === "true";

const nextConfig: NextConfig = {
  trailingSlash: true,
  // 避免 /admin/api/* 被 308 到带尾斜杠，开发代理才会通
  skipTrailingSlashRedirect: true,
  images: { unoptimized: true },
  // CI / 导出构建不访问 Google Fonts，避免 webpack 因外网失败
  ...(exporting
    ? { output: "export" as const }
    : {
        async rewrites() {
          return [
            { source: "/admin/:path*", destination: "http://127.0.0.1:8089/admin/:path*" },
          ];
        },
      }),
};

export default nextConfig;

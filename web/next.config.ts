import type { NextConfig } from "next";

const API_ORIGIN = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` },
      { source: "/store/:path*", destination: `${API_ORIGIN}/store/:path*` },
      { source: "/static/:path*", destination: `${API_ORIGIN}/static/:path*` },
      { source: "/ad_video/:path*", destination: `${API_ORIGIN}/ad_video/:path*` },
    ];
  },
};

export default nextConfig;

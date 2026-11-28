import type { NextConfig } from "next";

const BACKEND = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Pin the project root so a stray package-lock.json higher up is ignored.
  outputFileTracingRoot: process.cwd(),
  // The browser calls /api/... on this same site; Next forwards it to FastAPI.
  // One origin means no CORS, and phones on the same Wi-Fi work too.
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },
      { source: "/health", destination: `${BACKEND}/health` },
    ];
  },
};

export default nextConfig;

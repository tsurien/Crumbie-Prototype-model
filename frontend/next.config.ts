import type { NextConfig } from "next";

/**
 * The browser only talks to this app. `/api/*` is forwarded to the backend (same origin, so login
 * cookies work and no CORS is needed). `app/api/health/route.ts` stays here: filesystem routes win
 * over rewrites. Rewrites are baked in at build time, so set BACKEND_INTERNAL_URL before
 * `npm run build` (docker compose passes it as a build arg).
 */
const backend = process.env.BACKEND_INTERNAL_URL ?? "http://backend:8000";

const nextConfig: NextConfig = {
  // Docker 이미지 경량화를 위한 standalone 빌드
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default nextConfig;

/** @type {import('next').NextConfig} */
const nextConfig = {
  compress: false,
  output: "standalone",
  async rewrites() {
    const backend = process.env.ZHIWEI_BACKEND_URL ?? "http://127.0.0.1:2024";
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  experimental: {
    serverActions: {
      bodySizeLimit: "10mb",
    },
  },
};

export default nextConfig;

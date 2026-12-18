import type { Metadata, Viewport } from "next";
import "../themes/crumbie-pet-theme/tokens.css";
import "./mockup.css";
import { MockStateProvider } from "./_components/MockState";

export const metadata: Metadata = {
  title: "크럼비 · 반려동물 성장 기록",
  description: "AI 기반 반려동물 성장 기록·다이어리 및 생활 관리 플랫폼 (UI 목업)",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#fbfcff" },
    { media: "(prefers-color-scheme: dark)", color: "#121829" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko" data-theme="light">
      <head>
        <link
          rel="stylesheet"
          href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"
        />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Gaegu:wght@400;700&family=Nanum+Pen+Script&display=swap" />
      </head>
      <body>
        <MockStateProvider>{children}</MockStateProvider>
      </body>
    </html>
  );
}

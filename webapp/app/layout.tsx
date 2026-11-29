import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "ScaraDatum — Trajectory Studio",
  description:
    "Synchronized video and 3D comparison of Basalt, ORB-SLAM3, COLMAP and fusion trajectories, plus per-metric implementation stats.",
};

export const viewport: Viewport = {
  themeColor: "#05070d",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

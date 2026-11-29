import type { Metadata } from "next";
import StatsView from "@/components/StatsView";

export const metadata: Metadata = {
  title: "ScaraDatum — Implementation Stats",
  description:
    "Per-metric comparison of Basalt, ORB-SLAM3, COLMAP and future trajectory estimators.",
};

export default function StatsPage() {
  return <StatsView />;
}

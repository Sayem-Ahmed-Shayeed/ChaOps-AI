// The board's right-hand column: how the mesh is doing (from the incidents on the board) and how Sardar itself
// is doing (from the same endpoints as the Platform health page, every 5 seconds). Each source can fail on its own.

import type { IncidentSummary } from "../../types";
import { MeshPanel } from "./MeshPanel";
import { PlatformCard, MockPlatformNote } from "./PlatformCard";
import { WeekGrid } from "./WeekGrid";

export function HealthRail({ incidents, live }: { incidents: IncidentSummary[]; live: boolean }) {
  return (
    <div className="space-y-5">
      <MeshPanel incidents={incidents} live={live} />
      {live ? <PlatformCard /> : <MockPlatformNote />}
      <WeekGrid incidents={incidents} />
    </div>
  );
}

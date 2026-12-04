// Settings (PLAN.md section 3.2 and 7.1): the kill switch, autonomy levels, reading, long-window
// assumption, adapters, and the SLO editor. Every change goes to the API, which records it and
// recomputes open incidents from stored data. A refused change leaves the last good settings active.

import { getIdentity } from "../api";
import { useSource } from "../data";
import { SettingsControls } from "./settings/SettingsControls";
import { SloEditor } from "./settings/SloEditor";

const ROLE_NAMES: Record<string, string> = {
  sre: "SRE on call",
  platform_engineer: "platform engineer",
  service_owner: "service owner",
  manager: "engineering manager",
  auto_agent: "auto-agent",
};

function RoleNote() {
  const role = getIdentity().role;
  const can =
    role === "platform_engineer"
      ? "may change everything on this page"
      : role === "sre"
        ? "may use the kill switch and change autonomy. The SLO and the other settings need a platform engineer"
        : "may only read this page";
  return (
    <p className="text-sm text-stone-600">
      Acting as <span className="font-medium">{ROLE_NAMES[role] ?? role}</span>: {can}. The API checks every change.
    </p>
  );
}

export function SettingsPage() {
  const source = useSource();
  return (
    <div className="space-y-6">
      {source === "mock" && (
        <p className="rounded-lg border border-chai-200 bg-chai-50 px-4 py-2 text-sm text-chai-800">
          <span className="font-semibold">Mock settings.</span> Changes stay in this browser tab and are not saved. Switch
          to Live in the top bar once the API serves /settings and /slo.
        </p>
      )}
      <div>
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Settings</h1>
        <RoleNote />
      </div>
      <SettingsControls />
      <SloEditor />
    </div>
  );
}

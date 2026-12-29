// =============================================================================
// === frontend/components/RoleBadge.tsx ===
// G45-3b (29 Des 2026): in which role somebody made a change, at that moment (backend/apps/core/acting.py). Shown
// beside the name in «Riwayat perubahan» and in the day panel. Nothing when the role isn't known (older changes).
// =============================================================================
const COLORS: Record<string, [string, string]> = {
  staff: ["var(--hazard-light)", "var(--hazard-dark)"], worker: ["var(--workshop-lt)", "var(--workshop)"],
  system: ["var(--paper-2)", "var(--steel)"],
};

export default function RoleBadge({ role, label, name }: { role: string; label: string; name?: string }) {
  if (!label) return null;
  const [background, color] = COLORS[role] ?? ["var(--info-soft)", "var(--action)"];
  return (
    <span style={{ background, color, borderRadius: 20, padding: "1px 9px", fontSize: 12, fontWeight: 700, whiteSpace: "nowrap" }}>
      {label}{name ? ` · ${name}` : ""}</span>
  );
}

// =============================================================================
// === frontend/components/guide/HelpLink.tsx ===
// G30-3 (10 Des 2026): the small "Panduan" pill next to a page title, opening the office manual at the chapter
// for that page (/dashboard/panduan#to). The build fails if `to` is not a chapter or sub-heading id of the
// office Panduan (scripts/check-guide-links.js), so a renamed chapter never leaves a dead link behind.
// =============================================================================
import { BookOpen } from "lucide-react";
import Link from "next/link";

export default function HelpLink({ to }: { to: string }) {
  return (
    <Link href={`/dashboard/panduan#${to}`} className="no-print" title="Buka panduan untuk halaman ini"
          style={{ display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 10, padding: "3px 10px", borderRadius: 999,
                   border: "1px solid var(--line)", background: "var(--paper)", color: "var(--midnight)", textDecoration: "none",
                   fontSize: 12.5, fontWeight: 600, letterSpacing: 0, lineHeight: 1.4, verticalAlign: "middle", whiteSpace: "nowrap" }}>
      <BookOpen size={13} /> Panduan
    </Link>
  );
}

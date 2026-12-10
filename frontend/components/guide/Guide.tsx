"use client";
// =============================================================================
// G30-2 (10 Des 2026): building blocks of the Panduan (office and phone). Plain, printable markup: the whole
// manual is one page per audience, so Cmd/Ctrl + P makes the PDF Anthony asked for.
// G30-3: a chapter can be shown only to some readers (show), sub-headings are link targets too (Sub), and a
// "Di perusahaan Anda" box tells "still loading" (lines undefined) apart from "could not load" (null).
// Every id used by a "Panduan" link is checked at build time: scripts/check-guide-links.js.
// =============================================================================
import { ImageIcon, Info } from "lucide-react";
import type { ReactNode } from "react";

export interface Chapter<C> {
  id: string;
  title: string;
  lead: string;
  body: (ctx: C) => ReactNode;
  show?: (ctx: C) => boolean;      // G30-3: e.g. "Untuk atasan" only on an atasan's phone; default: everyone
}

/** The chapters this reader sees, in order (numbering follows this list). */
export function visible<C>(chapters: Chapter<C>[], ctx: C): Chapter<C>[] {
  return chapters.filter((c) => !c.show || c.show(ctx));
}

/** Numbered steps. */
export function Steps({ children }: { children: ReactNode }) {
  return <ol style={{ paddingLeft: 22, margin: "8px 0 12px", display: "grid", gap: 6, lineHeight: 1.55 }}>{children}</ol>;
}

/** A sub-heading that "Panduan" links can jump to (/dashboard/panduan#id). */
export function Sub({ id, children }: { id: string; children: ReactNode }) {
  return <h3 id={id} style={{ fontSize: 16, margin: "14px 0 4px", scrollMarginTop: 20 }}>{children}</h3>;
}

/** "Di perusahaan Anda": this company's own rules, read live from its settings.
 *  lines: undefined = still loading, null = could not load, [] = nothing to say. */
export function Company({ lines, empty, where }: { lines: string[] | null | undefined; empty?: string; where?: string }) {
  return (
    <div style={{ background: "var(--marigold-soft)", color: "var(--marigold-ink)", borderRadius: 10, padding: "10px 14px",
                  margin: "10px 0 14px", fontSize: 13.5, lineHeight: 1.55, breakInside: "avoid" }}>
      <div style={{ fontWeight: 800, marginBottom: 4 }}>Di perusahaan Anda</div>
      {lines === undefined ? <div>Memuat…</div>
        : lines && lines.length
          ? <ul style={{ margin: 0, paddingLeft: 18 }}>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
          : <div>{empty ?? "Belum bisa dimuat. Muat ulang halaman ini."}</div>}
      {where && <div style={{ marginTop: 6, fontSize: 12.5 }}>Diubah di: <b>{where}</b></div>}
    </div>
  );
}

/** A tip or warning in the text. */
export function Note({ children }: { children: ReactNode }) {
  return (
    <div style={{ display: "flex", gap: 8, background: "var(--workshop-lt)", color: "var(--workshop)", borderRadius: 10,
                  padding: "8px 12px", margin: "8px 0 12px", fontSize: 13.5, lineHeight: 1.5, breakInside: "avoid" }}>
      <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} /><div>{children}</div>
    </div>
  );
}

/** Where a screenshot will go (filled in later). */
export function Picture({ of }: { of: string }) {
  return (
    <div style={{ border: "1px dashed var(--line)", borderRadius: 10, padding: "14px 12px", margin: "8px 0 12px",
                  color: "var(--steel)", fontSize: 12.5, display: "flex", alignItems: "center", gap: 8 }}>
      <ImageIcon size={16} /> Gambar: {of}
    </div>
  );
}

/** A question from the FAQ. */
export function QA({ q, children }: { q: string; children: ReactNode }) {
  return (
    <div style={{ margin: "12px 0 16px", breakInside: "avoid" }}>
      <div style={{ fontWeight: 700, fontSize: 15, color: "var(--midnight)" }}>{q}</div>
      <div style={{ lineHeight: 1.6, marginTop: 2 }}>{children}</div>
    </div>
  );
}

export function ChapterView<C>({ c, ctx, n }: { c: Chapter<C>; ctx: C; n: number }) {
  return (
    <section id={c.id} className="guide" style={{ scrollMarginTop: 20, marginBottom: 34, breakInside: "auto" }}>
      <h2 style={{ fontSize: 21, fontWeight: 800, color: "var(--midnight)", margin: "0 0 4px" }}>{n}. {c.title}</h2>
      <div style={{ color: "var(--steel)", fontSize: 14, marginBottom: 10 }}>{c.lead}</div>
      <div style={{ fontSize: 14.5, lineHeight: 1.6 }}>{c.body(ctx)}</div>
    </section>
  );
}

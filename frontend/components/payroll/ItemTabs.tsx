"use client";
// =============================================================================
// Item manual (app/dashboard/payroll/run/item): its columns in four tabs (G47, 30 Des 2026).
// The page grew to 13 columns once the tarif of Produksi arrived, 5 of them read-only, so HR had to scroll sideways
// to type and again to see Bersih. Now:
//   earning    Penghasilan     what HR types
//   deduction  Potongan        what HR types, plus Sisa pinjaman
//   produksi   Dari Produksi   worked out from the daily records, read-only (hidden when there is none)
//   all        Semua           everything, as before G47
// A new column or tarif finds its own tab (tabOf); nothing is listed by name here. Presentation only: what is saved
// does not depend on the open tab.
// =============================================================================
import type { GridColumn } from "@/lib/api/payroll";

export type ItemTab = "earning" | "deduction" | "produksi" | "all";
export interface TabInfo { key: ItemTab; label: string; columns: number; amount: string; dirty: boolean }

const REMEMBER = "seegaji.item-manual.tab";
const LABEL: Record<ItemTab, string> = { earning: "Penghasilan", deduction: "Potongan", produksi: "Dari Produksi", all: "Semua" };
export const TABS: ItemTab[] = ["earning", "deduction", "produksi", "all"];
export const tabLabel = (t: ItemTab) => LABEL[t];

/** a tarif filled through Produksi (or worked out from it): shown here, never typed here (G26-2, G43-1a) */
export const fromProduksi = (c?: GridColumn) => !!c && !!c.rate && (!!c.made || c.source === "produksi");

/** the one tab, next to Semua, where a column lives */
export const tabOf = (c: GridColumn): ItemTab => (fromProduksi(c) ? "produksi" : c.kind);

/** the last tab used in this browser (a convenience: it may be blocked or empty) */
export function rememberedTab(): ItemTab {
  try {
    const t = window.localStorage.getItem(REMEMBER) as ItemTab | null;
    return t && TABS.includes(t) ? t : "earning";
  } catch { return "earning"; }
}
export function rememberTab(t: ItemTab) {
  try { window.localStorage.setItem(REMEMBER, t); } catch { /* private window: not remembered */ }
}

export function ItemTabs({ tabs, current, onPick }: { tabs: TabInfo[]; current: ItemTab; onPick: (t: ItemTab) => void }) {
  return (
    <div className="item-tabs" role="tablist" aria-label="Kelompok kolom">
      {tabs.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={t.key === current} onClick={() => onPick(t.key)}>
          <b>{t.label}{t.dirty && <i title="Ada isian yang belum disimpan" aria-label="Ada isian yang belum disimpan" />}</b>
          <span>{t.columns} kolom{t.amount && ` · ${t.amount}`}</span>
        </button>
      ))}
    </div>
  );
}

import { describe, it, expect } from "vitest";
import { baselineRangeRows, altColumn } from "@/lib/baselineRange";
import type { BaselineSensitivity, SensitivityLeg } from "@/lib/types";

function leg(over: Partial<SensitivityLeg>): SensitivityLeg {
  return {
    land_share_pct: 60, gross_pct_of_levy: 20, net_pct_of_levy: 10,
    median_change_pct_residential: 1, share_paying_more_pct: 50, ...over,
  };
}

const b: BaselineSensitivity = {
  pro_scale_central: 2.5,
  pro_scale_low: 1,
  central: leg({
    by_income_quintile: [
      { quintile: 1, median_change_pct: 0, median_change_pct_residential: 0, total_change_pct: -17.4 },
      { quintile: 5, median_change_pct: 0, median_change_pct_residential: 0, total_change_pct: 18.9 },
    ],
  }),
  low: leg({
    gross_pct_of_levy: 30, net_pct_of_levy: 15, share_paying_more_pct: 42,
    by_income_quintile: [
      { quintile: 1, median_change_pct: 0, median_change_pct_residential: 0, total_change_pct: -27.6 },
      { quintile: 5, median_change_pct: 0, median_change_pct_residential: 0, total_change_pct: 3.9 },
    ],
  }),
};

describe("baselineRangeRows", () => {
  it("pairs central and lower-bound figures, headline rows first", () => {
    const rows = baselineRangeRows(b);
    // net (sum of increases) when published, else half the gross figure
    expect(rows[0]).toMatchObject({ label: "Part de l'impôt qui change de payeur", central: 10, low: 15 });
    expect(rows[1]).toMatchObject({ central: 50, low: 42 });
    const q1 = rows.find((r) => r.label === "Quartiers les plus modestes");
    expect(q1).toMatchObject({ central: -17.4, low: -27.6, format: "signed" });
  });
  it("skips quintiles absent from both legs", () => {
    expect(baselineRangeRows(b).filter((r) => r.label.includes("quintile"))).toHaveLength(0);
  });
  it("reads the within-commune ranking for territories, tolerating its absence", () => {
    const rows = baselineRangeRows(b, true);
    expect(rows).toHaveLength(3); // headline rows only
  });
  it("names the ranking on a territory's income rows, not on a commune's", () => {
    const within = (l: SensitivityLeg) => leg({ by_income_quintile_within: l.by_income_quintile });
    const ring = baselineRangeRows({ ...b, central: within(b.central), low: within(b.low) }, true);
    expect(ring).toHaveLength(5);
    for (const r of ring.slice(3)) expect(r.sublabel).toMatch(/classés dans chaque commune/);
    for (const r of baselineRangeRows(b).slice(3)) expect(r.sublabel).toBe("variation totale du groupe");
  });
  it("keeps a null when one leg lacks a figure", () => {
    const partial = { ...b, low: leg({ by_income_quintile: null }) };
    const q1 = baselineRangeRows(partial).find((r) => r.label === "Quartiers les plus modestes");
    expect(q1).toMatchObject({ central: -17.4, low: null });
  });
});

describe("alternative column heading", () => {
  it("names the local 2017 estimate, and the raw proxy in older payloads", () => {
    expect(altColumn({ ...b, low_source: "th2017" })).toEqual({
      label: "Variante locale", sub: "taxe d'habitation 2017",
    });
    expect(altColumn(b).label).toBe("Hypothèse plancher");
    expect(altColumn({ ...b, low_source: "cfe_raw" }).sub).toBe("locaux professionnels ×1");
    expect(altColumn({ ...b, low_source: "mixed" }).label).toBe("Variante locale");
  });
});

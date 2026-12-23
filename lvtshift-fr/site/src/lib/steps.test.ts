import { describe, expect, it } from "vitest";
import { missingStepsNote, stepTable } from "./steps";
import { loadCommune, loadIndex } from "./data";
import type { CategoryRow, QuintileRow } from "./types";

const cat = (category: string, extra: Partial<CategoryRow> = {}): CategoryRow => ({
  category, label_fr: category, parcels: 100, share_of_parcels_pct: 10,
  median_change_pct: 1, median_change_eur: 1, count_paying_more: 1,
  share_paying_more_pct: 1, ...extra,
});
const q = (quintile: number, extra: Partial<QuintileRow> = {}): QuintileRow => ({
  quintile, median_income_eur: 20000, median_change_pct: 1,
  median_change_pct_residential: 1, parcels: 100, ...extra,
});
const s = (a: number, b: number) => ({
  step_revaluation_pct: a, step_land_pct: b, total_change_pct: Math.round((a + b) * 10) / 10,
});

describe("stepTable", () => {
  it("keeps rows with both steps, quintiles in order", () => {
    const t = stepTable([cat("Maisons", s(4, 7.5)), cat("Autres")], [q(5, s(6, 1.8)), q(1, s(-9, -3.4))]);
    expect(t.categories.map((r) => r.key)).toEqual(["Maisons"]);
    expect(t.categories[0]).toMatchObject({ revaluation: 4, land: 7.5, total: 11.5 });
    expect(t.quintiles.map((r) => r.key)).toEqual(["q1", "q5"]);
    expect(t.quintiles[0].label).toBe("20 % les plus modestes");
  });

  it("leaves out older payloads and partial rows", () => {
    expect(stepTable([cat("Maisons")], [q(1)])).toEqual({ categories: [], quintiles: [] });
    expect(stepTable([cat("X", { ...s(1, 2), step_land_pct: null })], null).categories).toEqual([]);
    expect(stepTable([cat("X", { ...s(1, 2), total_change_pct: Number.NaN })], null).categories).toEqual([]);
  });
});

describe("missingStepsNote", () => {
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const ring = communes.find((c) => c.kind === "territory")!;
  const withCalibrated = (members_calibrated: number, by_category: CategoryRow[]) => ({
    ...ring, by_category,
    coverage: { members_total: 19, members_modeled: 19, members_missing: [] },
    provenance: { ...ring.provenance, current_tax_baseline: { method: "mixed", members_calibrated } },
  });
  const partial = [cat("Industriel", s(0, -5)), cat("Maisons", { total_change_pct: 4 })];

  it("explains categories blanked by a member without a usable tax split", () => {
    expect(missingStepsNote(withCalibrated(18, partial))).toMatch(/^Une catégorie .* une des 19 communes .* cette commune /);
    expect(missingStepsNote(withCalibrated(17, partial))).toMatch(/2 des 19 communes .* ces communes /);
  });
  it("stays silent when every member is calibrated, nothing is missing, or on a single commune", () => {
    expect(missingStepsNote(withCalibrated(19, partial))).toBeNull();
    expect(missingStepsNote(withCalibrated(18, [cat("Industriel", s(0, -5)), cat("Autres", { total_change_pct: null })]))).toBeNull();
    expect(missingStepsNote({ ...withCalibrated(18, partial), kind: "commune" })).toBeNull();
  });
  it("does not blame a member when a withheld category could be the reason", () => {
    expect(missingStepsNote(withCalibrated(18, [...partial, cat("Autres", { total_change_pct: null })]))).toBeNull();
  });
  it("reads as intended on the Lille ring", () => {
    const lille = communes.find((c) => c.commune_key === "lille-premiere-couronne")!;
    expect(missingStepsNote(lille)).toMatch(
      /^7 catégories de bien ne figurent pas .* une des 19 communes .* Les catégories présentes dans cette commune ne sont donc pas décomposées/,
    );
  });
  it("leaves no published ring with an unexplained gap", () => {
    for (const c of communes.filter((x) => x.kind === "territory")) {
      const gap = c.by_category.some((r) => r.total_change_pct != null && r.step_land_pct == null);
      expect(missingStepsNote(c) != null, c.commune_key).toBe(gap);
    }
  });
});

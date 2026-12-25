import { describe, expect, it } from "vitest";
import { loadCommune, loadIndex } from "./data";
import {
  outsideLandShareBand,
  poorestTotals,
  variantComparison,
  variantNotAboveCentral,
  withoutQuintiles,
} from "./methodologyFacts";
import { panelLandShares } from "./panel";

// Reads site/public/data, like the build does: these figures are quoted in
// the methodology page, so a rerun that moves them should be noticed here.
const { communes: index } = loadIndex();
const payloads = index.map((c) => loadCommune(c.commune_key));

describe("methodology facts on the published data", () => {
  it("counts the communes outside the land-share band", () => {
    expect(outsideLandShareBand(panelLandShares(index, loadCommune).values())).toEqual({
      above: 28, below: 10, of: 221,
    });
  });

  it("does not count the band's own limits as outside", () => {
    expect(outsideLandShareBand([40, 65, 39.9, 65.1])).toEqual({ above: 1, below: 1, of: 4 });
  });

  it("names the communes where the variant is not above the central case", () => {
    expect(variantNotAboveCentral(payloads).sort((a, b) => a.localeCompare(b, "fr"))).toEqual([
      "Bourg-en-Bresse", "Épernay", "Équennes-Éramecourt", "Figeac", "Gimont", "La Rochelle", "Marboz",
    ]);
    const cmp = variantComparison(payloads);
    expect(cmp.above).toHaveLength(12);
    expect(cmp.notAbove).toHaveLength(7);
    expect(cmp.comparable).toBe(19);
  });

  it("excludes single communes missing a baseline share from comparable counts", () => {
    const missing = {
      name: "Sans variante",
      kind: "commune" as const,
      provenance: {
        construction_cost_eur_m2: null,
        land_share_bounds: [],
        note: "",
        current_tax_baseline: {
          method: "floor_area",
          target_professional_share: 0.25,
          target_professional_low_share: null,
        },
      },
    };
    const cmp = variantComparison([...payloads, missing]);
    expect(cmp.above).toHaveLength(12);
    expect(cmp.notAbove).toHaveLength(7);
    expect(cmp.comparable).toBe(19);
  });

  it("names the communes without an income split", () => {
    expect(withoutQuintiles(payloads).sort((a, b) => a.localeCompare(b, "fr"))).toEqual([
      "Cahors", "Équennes-Éramecourt", "Figeac", "Gimont", "Marboz",
    ]);
  });

  it("reads the poorest fifth in Paris and Lyon", () => {
    expect(poorestTotals(loadCommune("paris"))).toEqual({ central: -25.8, local: -15.7 });
    expect(poorestTotals(loadCommune("lyon"))).toEqual({ central: -21.7, local: -11.7 });
  });

  it("dates the two Ain communes by the tax year actually used", () => {
    const years = Object.fromEntries(payloads.map((c) => [c.commune_key, c.reference_year]));
    expect(Object.keys(years).filter((k) => years[k] !== 2025).sort()).toEqual([
      "bourg-en-bresse", "marboz",
    ]);
    expect(years["marboz"]).toBe(2024);
  });
});

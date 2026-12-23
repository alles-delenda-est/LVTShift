import { describe, expect, it } from "vitest";
import { bothPayLessNote, countRange, exceptionNote, impactSummary, poorestSentence, quintileGaps, repeatedIncomeSplits } from "./impactSummary";
import { loadCommune, loadIndex } from "./data";
import type { Commune } from "./types";

describe("impactSummary on the published data", () => {
  // Reads site/public/data, like the build does: if a pipeline rerun changes
  // these counts, the home page text changes with them and this test says so.
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const s = impactSummary(communes);

  it("counts every published territory", () => {
    expect(s.territories).toBe(23);
  });

  // December 2026 payloads: 13 original territories + Lille & 1st ring, Brest &
  // Brest Métropole, 3 medium towns (Bourg-en-Bresse, Angoulême, Épernay) and
  // 3 villages (Marboz, Gimont, Équennes-Éramecourt).
  it("matches the central-case figures in the published payloads", () => {
    expect(s.housesPayMore).toBe(16);
    expect(s.smallBuildingsAnalysable).toBe(22); // Équennes-Éramecourt has no 2–4 blocks
    expect(s.smallBuildingsPayLess).toBe(11);
    expect(s.blocksAnalysable).toBe(22); // Équennes-Éramecourt has no 5+ blocks
    expect(s.blocksPayLess).toBe(22);
    expect(s.poorestAnalysable).toBe(17); // 5 small communes: no quintiles; Brest counted once
    expect(s.poorestPayLess).toBe(13);
    expect(s.poorestBelowRichest).toBe(15); // Villeurbanne & Bourg-en-Bresse
    expect(s.houseMedianMin).toBe(-35.8); // Gimont
    expect(s.houseMedianMax).toBe(117.9); // Paris
    expect(s.shiftMin).toBe(23.3); // Paris
    expect(s.shiftMax).toBe(53.7); // Gimont
  });

  it("matches the local-variant figures in the published payloads", () => {
    expect(s.alt).toEqual({
      housesPayMore: 18,
      smallBuildingsAnalysable: 22,
      smallBuildingsPayLess: 12,
      blocksAnalysable: 22,
      blocksPayLess: 22,
      poorestAnalysable: 17,
      poorestPayLess: 10,
      poorestBelowRichest: 15,
      poorestRiseHouseholdFalls: 7,
    });
    expect(s.poorestBelowRichestBoth).toBe(15);
  });

  it("counts Brest once: the métropole's income split is the commune's own", () => {
    expect([...repeatedIncomeSplits(communes)]).toEqual(["brest-metropole"]);
    expect(s.repeatedIncomeSplits).toEqual(["Brest et Brest métropole"]);
    // without the commune on the site, the métropole's split counts
    const alone = communes.filter((c) => c.commune_key !== "brest");
    expect(repeatedIncomeSplits(alone).size).toBe(0);
    expect(impactSummary(alone).poorestAnalysable).toBe(17);
  });
});

describe("the exceptions to the « sur 17 » headline", () => {
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const s = impactSummary(communes);

  it("lists Villeurbanne and Bourg-en-Bresse, explaining 15 sur 17", () => {
    expect(s.poorestExceptions).toEqual([
      {
        name: "Villeurbanne",
        central: { poorest: 0.1, richest: -4.8 },
        local: { poorest: 12.8, richest: 6.3 },
      },
      {
        name: "Bourg-en-Bresse",
        central: { poorest: 14.1, richest: 2.3 },
        local: { poorest: 19.8, richest: 7.5 },
      },
    ]);
    expect(s.poorestAnalysable - s.poorestExceptions.length).toBe(s.poorestBelowRichestBoth);
  });

  it("is written in two lines naming the exceptions", () => {
    expect(exceptionNote(s.poorestExceptions)).toEqual([
      "Exceptions : Villeurbanne, Bourg-en-Bresse.",
      "Dans ces territoires, les quartiers les plus modestes ne s’en sortent pas mieux que les plus aisés dans au moins une hypothèse.",
    ]);
  });

  it("has no note when there is no exception", () => {
    expect(exceptionNote([])).toBeNull();
    const clean = impactSummary([loadCommune("grenoble"), loadCommune("paris")]);
    expect(clean.poorestExceptions).toEqual([]);
  });

  it("covers a failure in the central case and in both", () => {
    const e = { name: "X", central: { poorest: 2, richest: 1 }, local: { poorest: -5, richest: -1 } };
    expect(exceptionNote([e])![0]).toContain("dans le cas central");
    expect(exceptionNote([e])![1]).toContain("4,0 points");
    const both = exceptionNote([{ ...e, local: { poorest: 3, richest: 1 } }]);
    expect(both).toHaveLength(2); // one line per hypothesis
    expect(exceptionNote([{ ...e, local: null }])).toHaveLength(1);
    expect(exceptionNote([e, { ...e, name: "Y" }])![0]).toBe("Exceptions : X, Y.");
  });
});

describe("quintileGaps on the published data", () => {
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const s = impactSummary(communes);
  const gaps = quintileGaps(communes);

  it("has one row per territory the counts analyse, and agrees with them", () => {
    expect(gaps).toHaveLength(s.poorestAnalysable);
    expect(gaps.filter((g) => g.poorest < 0)).toHaveLength(s.poorestPayLess);
    expect(gaps.filter((g) => g.poorest < g.richest)).toHaveLength(s.poorestBelowRichest);
  });

  it("orders the widest advantage for the poorest first", () => {
    expect(gaps[0].commune_key).toBe("roubaix"); // −33,3 % vs +48,5 %
    expect(gaps[0]).toMatchObject({ poorest: -33.3, richest: 48.5 });
    expect(gaps.at(-1)!.commune_key).toBe("bourg-en-bresse"); // +14,1 % vs +2,3 %
    const diffs = gaps.map((g) => g.poorest - g.richest);
    expect(diffs).toEqual([...diffs].sort((a, b) => a - b));
  });

  it("leaves out territories without an income split", () => {
    const keys = gaps.map((g) => g.commune_key);
    expect(keys).not.toContain("cahors");
    expect(keys).not.toContain("figeac");
    expect(keys).not.toContain("marboz");
    expect(keys).not.toContain("gimont");
    expect(keys).not.toContain("equennes-eramecourt");
  });
});

describe("impactSummary without a comparable variant", () => {
  const base = loadCommune("paris");

  it("drops the variant counts when a territory lacks one", () => {
    const without: Commune = { ...base, baseline_sensitivity: null };
    const s = impactSummary([base, without]);
    expect(s.alt).toBeNull();
    expect(s.poorestBelowRichestBoth).toBe(s.poorestBelowRichest);
  });

  it("drops them when the variant lacks quintiles the central case has", () => {
    const b = base.baseline_sensitivity!;
    const noQuintiles: Commune = {
      ...base,
      baseline_sensitivity: { ...b, low: { ...b.low, by_income_quintile: null } },
    };
    expect(impactSummary([noQuintiles]).alt).toBeNull();
  });
});

describe("countRange", () => {
  it("gives one number when both hypotheses agree", () => {
    expect(countRange(11, 11, 13)).toBe("11 sur 13");
    expect(countRange(11, undefined, 13)).toBe("11 sur 13");
  });

  it("gives the lower count first", () => {
    expect(countRange(9, 6, 13)).toBe("6 à 9 sur 13");
    expect(countRange(11, 12, 13)).toBe("11 à 12 sur 13");
  });
});

describe("bothPayLessNote", () => {
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const gaps = quintileGaps(communes);
  it("names the territories where both groups pay less and who pays more in total", () => {
    const note = bothPayLessNote(communes, gaps)!;
    // November 2026 (PR #85): Grenoble, La Rochelle, Annemasse and the Lyon ring
    expect(note).toMatch(/^À Grenoble, à La Rochelle, à Annemasse et dans la couronne lyonnaise \(pour les communes assez grandes pour être découpées par revenu\), les logements des quartiers les plus modestes/);
    expect(note).toContain("×5 à Grenoble");
    expect(note).toContain("×20 à La Rochelle");
    expect(note).toContain("dans la couronne lyonnaise");
    // Commercial pays more in total in La Rochelle only, though its median falls
    expect(note).toContain("les commerces");
    expect(note).toContain("les bailleurs sociaux");
    expect(note).toContain("les autres bâtiments");
    expect(note).toContain("au sein même des ménages, sur les maisons individuelles");
  });
  it("says nothing when a group pays more everywhere", () => {
    expect(bothPayLessNote(communes, gaps.filter((g) => g.richest > 0))).toBeNull();
  });
});

describe("poorestSentence", () => {
  const all = loadIndex().communes.map((c) => loadCommune(c.commune_key));

  it("states the published counts and names every exception", () => {
    const t = poorestSentence(impactSummary(all));
    expect(t).toContain("dans 15 des 17 territoires");
    expect(t).toMatch(/exceptions : (Villeurbanne et Bourg-en-Bresse|Bourg-en-Bresse et Villeurbanne)/);
    expect(t).toContain("baisse dans 13 de ces 17 territoires dans le cas central et dans 10 dans la variante locale");
    expect(t).toContain("Dans les 4 territoires où il ne baisse pas dans le cas central, le ménage type des quartiers les plus modestes paie tout de même moins");
  });

  it("claims nothing about the typical household unless it pays less in every rise", () => {
    const v = loadCommune("villeurbanne");
    const rows = v.by_income_quintile!.map((r) =>
      r.quintile === 1 ? { ...r, household_median_change_pct: 3 } : r);
    const t = poorestSentence(impactSummary([{ ...v, by_income_quintile: rows }]));
    expect(t).toContain("exception : Villeurbanne");
    expect(t).not.toContain("ménage type");
  });

  it("counts an exact 0% poorest-fifth total with a falling typical household", () => {
    const v = loadCommune("villeurbanne");
    const rows = v.by_income_quintile!.map((r) =>
      r.quintile === 1 ? { ...r, total_change_pct: 0, household_median_change_pct: -5 } : r);
    const s = impactSummary([{ ...v, by_income_quintile: rows }]);
    expect(s.poorestPayLess).toBe(0);
    expect(s.poorestRiseHouseholdFalls).toBe(1);
    expect(poorestSentence(s)).toContain("Là où il ne baisse pas dans le cas central, le ménage type des quartiers les plus modestes paie tout de même moins");
  });

  it("is empty without any income split", () => {
    expect(poorestSentence(impactSummary([loadCommune("cahors")]))).toBe("");
  });
});

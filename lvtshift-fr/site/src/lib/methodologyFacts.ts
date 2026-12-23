import type { Commune } from "@/lib/types";

/**
 * Panel facts quoted in the methodology page's prose, computed from the
 * published payloads: written by hand, they went stale when communes were added.
 */

/** Register band for the imputed land share, % (preflight.LAND_SHARE_BAND). */
export const LAND_SHARE_BAND: readonly [number, number] = [40, 65];

export function outsideLandShareBand(shares: Iterable<number>): {
  above: number;
  below: number;
  of: number;
} {
  const v = [...shares];
  return {
    above: v.filter((x) => x > LAND_SHARE_BAND[1]).length,
    below: v.filter((x) => x < LAND_SHARE_BAND[0]).length,
    of: v.length,
  };
}

type WithBaseline = Pick<Commune, "name" | "kind" | "provenance">;

/** Single communes split by whether the local variant gives business premises
 *  (industry included) a larger share of today's tax than the central case.
 *  Communes missing either share are excluded from `comparable` so they are
 *  never miscounted as `above`. */
export function variantComparison(communes: WithBaseline[]): {
  above: string[];
  notAbove: string[];
  comparable: number;
} {
  const above: string[] = [];
  const notAbove: string[] = [];
  for (const c of communes) {
    if (c.kind === "territory") continue;
    const b = c.provenance.current_tax_baseline;
    const central = b?.target_professional_share;
    const local = b?.target_professional_low_share;
    if (central == null || local == null) continue;
    if (local > central) above.push(c.name);
    else notAbove.push(c.name);
  }
  return { above, notAbove, comparable: above.length + notAbove.length };
}

/** Communes where the local variant gives business premises (industry
 *  included) no larger a share of today's tax than the central case. */
export function variantNotAboveCentral(communes: WithBaseline[]): string[] {
  return variantComparison(communes).notAbove;
}

/** Single communes published without an income split. */
export function withoutQuintiles(
  communes: Pick<Commune, "name" | "kind" | "by_income_quintile">[],
): string[] {
  return communes
    .filter((c) => c.kind !== "territory" && !c.by_income_quintile?.length)
    .map((c) => c.name);
}

/** The poorest fifth's total change, %, central case and local variant. */
export function poorestTotals(
  c: Pick<Commune, "by_income_quintile" | "baseline_sensitivity">,
): { central: number | null; local: number | null } {
  const q1 = (rows?: { quintile: number; total_change_pct?: number | null }[] | null) =>
    rows?.find((r) => r.quintile === 1)?.total_change_pct ?? null;
  return {
    central: q1(c.by_income_quintile),
    local: q1(c.baseline_sensitivity?.low?.by_income_quintile),
  };
}

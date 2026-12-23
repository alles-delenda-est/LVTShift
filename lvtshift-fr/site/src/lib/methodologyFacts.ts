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

/** Communes where the local variant gives business premises (industry
 *  included) no larger a share of today's tax than the central case. */
export function variantNotAboveCentral(communes: WithBaseline[]): string[] {
  return communes
    .filter((c) => {
      if (c.kind === "territory") return false;
      const b = c.provenance.current_tax_baseline;
      const central = b?.target_professional_share;
      const local = b?.target_professional_low_share;
      return central != null && local != null && local <= central;
    })
    .map((c) => c.name);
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

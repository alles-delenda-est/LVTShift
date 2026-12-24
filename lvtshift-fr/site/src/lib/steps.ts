/**
 * Decomposition table data: the reform's change for each group split into
 * two steps that add up to its total (export_web._steps):
 *   1. today's tax with housing brought to market values (no other change);
 *   2. the move to the land tax (TVTN), end of the social housing
 *      exemptions included.
 * Each step is in % of the group's tax today. Rows without steps (withheld,
 * older payloads) are left out.
 */

import type { CategoryRow, Commune, QuintileRow } from "./types";
import { QUINTILE_LABELS } from "./baselineRange";

export interface StepRow {
  key: string;
  label: string;
  sublabel?: string;
  revaluation: number;
  land: number;
  total: number;
}

export interface StepTable {
  categories: StepRow[];
  quintiles: StepRow[];
}

type WithSteps = Pick<CategoryRow, "total_change_pct" | "step_revaluation_pct" | "step_land_pct">;

function steps(r: WithSteps) {
  const { step_revaluation_pct: a, step_land_pct: b, total_change_pct: t } = r;
  if (a == null || b == null || t == null) return null;
  if (![a, b, t].every(Number.isFinite)) return null;
  return { revaluation: a, land: b, total: t };
}

export function stepTable(
  byCategory: CategoryRow[],
  byQuintile: QuintileRow[] | null | undefined,
): StepTable {
  const categories: StepRow[] = [];
  for (const r of byCategory) {
    const s = steps(r);
    if (s) categories.push({ key: r.category, label: r.label_fr, ...s });
  }
  const quintiles: StepRow[] = [];
  for (const r of [...(byQuintile ?? [])].sort((x, y) => x.quintile - y.quintile)) {
    const s = steps(r);
    if (s)
      quintiles.push({
        key: `q${r.quintile}`,
        label: QUINTILE_LABELS[r.quintile] ?? `Quintile ${r.quintile}`,
        ...s,
      });
  }
  return { categories, quintiles };
}

/**
 * Ring pages: why property categories with a published total are absent from
 * the table. A member whose tax split could not be estimated (its open tax
 * data fail the model's plausibility check, so its tax is shared by floor
 * area) blanks the steps of every category it has (export_web). Null when
 * every member is calibrated, no category is missing, or a withheld category
 * could be the reason instead.
 */
export function missingStepsNote(
  c: Pick<Commune, "kind" | "by_category" | "coverage" | "provenance">,
): string | null {
  if (c.kind !== "territory") return null;
  const members = c.coverage?.members_modeled;
  const calibrated = c.provenance.current_tax_baseline?.members_calibrated;
  if (members == null || calibrated == null || calibrated >= members) return null;
  // a withheld row can blank every category for another reason (_steps_disclosable)
  if (c.by_category.some((r) => r.total_change_pct == null && r.total_change_eur == null)) return null;
  const published = c.by_category.filter((r) => r.total_change_pct != null);
  const missing = published.filter((r) => steps(r) == null).length;
  if (missing === 0) return null;
  const n = members - calibrated;
  const where = n > 1 ? `${n} des ${members} communes` : `une des ${members} communes`;
  return (
    `${missing > 1 ? `${missing} catégories de bien ne figurent` : "Une catégorie de bien ne figure"} pas dans ce tableau. ` +
    `Dans ${where} de la couronne, les données fiscales ouvertes ne permettent pas d’estimer de façon fiable ` +
    `la part des logements, des locaux professionnels et de l’industrie dans l’impôt actuel, dont ce calcul a besoin. ` +
    `Les catégories présentes dans ${n > 1 ? "ces communes" : "cette commune"} ne sont donc pas décomposées ; ` +
    `leur variation totale figure plus haut, dans « Impact par catégorie de bien ».`
  );
}

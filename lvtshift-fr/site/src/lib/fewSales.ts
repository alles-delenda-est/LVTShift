/**
 * Communes whose prices rest on few sales. The counts are the usable DVF sales
 * of houses and flats in the published runs (building plots are not counted), collected by sales_counts.py; a test checks that every
 * published commune has one.
 */
import counts from "./salesCounts.json";

/** Under this many usable sales over the five years, the site warns the reader.
 *  A judgement by the project owner (December 2026), not a statistical test. */
export const FEW_SALES = 50;

const COUNTS: Record<string, number> = counts;

/** The number of usable sales when it is low enough to warn about, else null. */
export function fewSales(communeKey: string): number | null {
  const n = COUNTS[communeKey];
  return n != null && n < FEW_SALES ? n : null;
}

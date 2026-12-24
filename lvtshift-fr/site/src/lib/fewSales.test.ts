import { describe, expect, it } from "vitest";
import { loadCommune, loadIndex } from "./data";
import { fewSales } from "./fewSales";

describe("fewSales", () => {
  const published = loadIndex().communes.flatMap((c) => {
    const d = loadCommune(c.commune_key);
    return d.members ? d.members.map((m) => m.commune_key) : [d.commune_key];
  });

  it("warns for Équennes-Éramecourt and Englos only", () => {
    const warned = [...new Set(published)].filter((k) => fewSales(k) != null);
    expect(warned.sort()).toEqual(["englos", "equennes-eramecourt"]);
    expect(fewSales("equennes-eramecourt")).toBe(8);
    expect(fewSales("englos")).toBe(40);
  });

  it("stays silent for well-covered or unknown communes and territories", () => {
    expect(fewSales("paris")).toBeNull();
    expect(fewSales("lille-premiere-couronne")).toBeNull();
    expect(fewSales("nowhere")).toBeNull();
  });
});

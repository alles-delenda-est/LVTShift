import { fewSales } from "@/lib/fewSales";

/** Warning above a commune's results when its prices rest on few sales. */
export default function FewSalesNote({
  communeKey,
  parcels,
}: {
  communeKey: string;
  parcels: number;
}) {
  const n = fewSales(communeKey);
  if (n == null) return null;
  return (
    <div role="note" className="border-l-4 border-rouge pl-4 mb-8 max-w-3xl">
      <p className="text-sm text-encre font-body leading-relaxed">
        <strong className="font-semibold">À lire avec prudence.</strong> Dans cette
        commune, les prix reposent sur {n} vente{n > 1 ? "s" : ""} de logements
        seulement en cinq ans, pour {parcels.toLocaleString("fr-FR")} parcelles étudiées. Une
        vente de plus ou de moins peut changer nettement les résultats :
        lisez-les comme une illustration, pas comme une estimation.
      </p>
    </div>
  );
}

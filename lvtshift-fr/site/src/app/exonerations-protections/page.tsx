import PagerLayout from "@/components/PagerLayout";
import Content from "@/content/pagers/exonerations-protections.mdx";
import { loadCommune, loadIndex } from "@/lib/data";
import { impactSummary, poorestSentence } from "@/lib/impactSummary";
import { socialSummary, socialSummarySentence } from "@/lib/socialHousing";

export const metadata = {
  title: "Exonérations et protections — Pour une terre productive",
  description:
    "Aucune protection des ménages n'est supprimée. La réforme s'installe sur cinq ans, inclut un report de paiement pour les propriétaires fragiles et n'accorde plus d'exonération aux bailleurs sociaux (celles en cours vont à leur terme), une aide cachée payée par les communes.",
};

export default function ExonerationsProtectionsPage() {
  // computed from the published payloads, so the sentences follow the model
  const communes = loadIndex().communes.map((c) => loadCommune(c.commune_key));
  const landlords = socialSummarySentence(socialSummary(communes));
  const sentence = poorestSentence(impactSummary(communes));
  // rings publish two income rankings: say which one these counts use
  const poorest =
    sentence && `${sentence} Pour les couronnes, les revenus sont classés au sein de chaque commune.`;
  return (
    <PagerLayout
      eyebrow="Exonérations et protections"
      title="Aucune protection des ménages n'est retirée — une est même ajoutée"
      lede="Les protections des ménages restent toutes en place, et la réforme en ajoute une pour le propriétaire riche en foncier mais pauvre en revenu. Seule disparaît l'exonération des bailleurs sociaux : une aide qui gagnerait à être visible, plutôt que payée par les communes."
    >
      <Content landlords={landlords} poorest={poorest} />
    </PagerLayout>
  );
}

import Link from "next/link";
import { loadCommune, loadIndex, loadValidation, loadRegister } from "@/lib/data";
import { listFr, pct, signedPct } from "@/lib/format";
import {
  outsideLandShareBand,
  poorestTotals,
  variantComparison,
  withoutQuintiles,
} from "@/lib/methodologyFacts";
import { panelLandShares } from "@/lib/panel";
import type { ValidationCheck, RegisterCommune, RegisterCheck } from "@/lib/types";

export const metadata = {
  title: "Méthodologie — Pour une terre productive",
  description:
    "Transparence méthodologique complète : imputation de la valeur du sol, confrontation au réel, registre d'ingestion et limites documentées.",
};

// ── Helpers ────────────────────────────────────────────────────────────────

function indepLabel(ind: string): string {
  if (ind === "independent") return "indépendant";
  if (ind === "data-quality") return "qualité des données";
  return ind;
}

/** Best comparable percentage for the given check, regardless of field name. */
function comparableValue(c: ValidationCheck): string {
  // Checks carrying the standard comparable field
  if (c.model_comparable_pct != null) {
    return pct(c.model_comparable_pct);
  }
  // Check 2 (part foncière): stored in extra field
  const lsp = c["model_land_share_pct"];
  if (typeof lsp === "number") return pct(lsp);
  // Check 3 (carte bâti): stored in extra field
  const bsp = c["model_built_share_pct"];
  if (typeof bsp === "number") return pct(bsp);
  return "—";
}

/** Descriptive label for the comparable value. */
function comparableLabel(c: ValidationCheck): string | null {
  if (c.model_comparable_label) return c.model_comparable_label;
  const lsp = c["model_land_share_pct"];
  if (typeof lsp === "number") return "part foncière modélisée";
  const bsp = c["model_built_share_pct"];
  if (typeof bsp === "number") return "part bâtie BD TOPO";
  return null;
}

// ── Badge sub-components (no state — safe in Server Component) ─────────────

function StatusBadge({ status }: { status: string }) {
  if (status === "ok") {
    return (
      <span className="inline-flex items-center px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide bg-marine/10 text-marine">
        ok
      </span>
    );
  }
  if (status === "non disponible") {
    return <span className="text-xs text-gris italic">non disponible</span>;
  }
  if (status === "flag") {
    return (
      <span className="inline-flex items-center px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide bg-amber-100 text-amber-700">
        signal
      </span>
    );
  }
  return <span className="text-xs text-gris">{status}</span>;
}

function VerdictBadge({ verdict }: { verdict: "OK" | "WARN" | "FAIL" }) {
  const cls =
    verdict === "OK"
      ? "bg-marine/10 text-marine"
      : verdict === "WARN"
        ? "bg-amber-100 text-amber-700"
        : "bg-rouge/10 text-rouge";
  return (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide ${cls}`}
    >
      {verdict}
    </span>
  );
}

// ── Pre-processed row shapes ───────────────────────────────────────────────

interface ValidationRow {
  communeName: string;
  communeKey: string;
  isFirst: boolean;
  rowSpan: number;
  check: ValidationCheck;
}

type RegisterDisplayRow =
  | { type: "main"; rc: RegisterCommune }
  | {
      type: "detail";
      rowKey: string;
      ch: RegisterCheck;
      verdict: "OK" | "WARN" | "FAIL";
    };

// ── Page ──────────────────────────────────────────────────────────────────

export default function MethodologiePage() {
  const { communes } = loadIndex();
  const {
    generated: registerDate,
    communes: registerCommunes,
    territory_members: registerTerritories,
  } = loadRegister();
  // Members of the territories: counted here, detailed in the full register
  const registerMembers = Object.values(registerTerritories ?? {}).flat();
  const membersWithAlert = registerMembers.filter((m) => m.verdict !== "OK").length;
  const membersWithoutIncomeChart = registerMembers.filter((m) =>
    m.checks.some((c) => c.check === "income_quintiles" && c.severity !== "OK"),
  ).length;

  // Figures quoted in the prose below, computed so they follow the payloads
  const payloads = communes.map((c) => loadCommune(c.commune_key));
  const band = outsideLandShareBand(panelLandShares(communes, loadCommune).values());
  const variant = variantComparison(payloads);
  const noQuintiles = withoutQuintiles(payloads);
  const inRegister = new Set(registerCommunes.map((rc) => rc.commune_key));
  const notInRegister = communes
    .filter((c) => c.kind !== "territory" && !inRegister.has(c.commune_key))
    .map((c) => c.name);
  const territoriesNotInRegister = communes
    .filter(
      (c) =>
        c.kind === "territory" &&
        !(registerTerritories && Object.hasOwn(registerTerritories, c.commune_key)),
    )
    .map((c) => c.name);
  const parisPoorest = poorestTotals(loadCommune("paris"));
  const lyonPoorest = poorestTotals(loadCommune("lyon"));

  // Validation rows: flatten all checks across all modellable communes
  const validationRows: ValidationRow[] = communes.flatMap((c) => {
    const validation = loadValidation(c.commune_key);
    if (!validation) return [];
    return validation.checks.map((check, i) => ({
      communeName: c.name,
      communeKey: c.commune_key,
      isFirst: i === 0,
      rowSpan: validation.checks.length,
      check,
    }));
  });

  // Register display rows: each commune row optionally followed by WARN/FAIL detail rows
  const registerRows: RegisterDisplayRow[] = [];
  for (const rc of registerCommunes) {
    registerRows.push({ type: "main", rc });
    for (const ch of rc.checks.filter((c) => c.severity !== "OK")) {
      registerRows.push({
        type: "detail",
        rowKey: `${rc.commune_key}-${ch.check}`,
        ch,
        verdict: rc.verdict,
      });
    }
  }

  return (
    <div className="max-w-6xl mx-auto px-6 py-10">
      {/* ── Page header ──────────────────────────────────────────────── */}
      <div className="mb-10 border-b border-lisere pb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-gris mb-2">
          Transparence méthodologique
        </p>
        <h2 className="font-display text-2xl md:text-[1.75rem] font-medium text-marine leading-tight mb-3">
          Méthodologie
        </h2>
        <p className="font-body text-base text-gris max-w-2xl leading-relaxed">
          Comment la valeur du sol est estimée parcelle par parcelle, comment
          les résultats sont confrontés à des données indépendantes, et quelles
          sont les limites documentées du modèle. Ce document est destiné aux
          journalistes, décideurs et pairs qui souhaitent évaluer la rigueur du
          travail.
        </p>
        <p className="font-body text-base text-gris max-w-2xl leading-relaxed mt-3">
          La réforme étudiée est une taxe sur la valeur du terrain nu (TVTN) :
          seul le sol est imposé, à sa valeur comme s&apos;il était nu, quel que
          soit ce qui y est construit ; le bâti ne l&apos;est plus. Les
          résultats par commune comme les scénarios nationaux l&apos;assoient
          sur le seul sol.
        </p>
      </div>

      {/* ── Positions de la réforme (hors modèle) ─────────────────────── */}
      <section aria-labelledby="positions" className="mb-12">
        <h3 id="positions" className="font-display text-xl font-medium text-marine mb-4">
          Positions de la réforme (hors modèle)
        </h3>
        <div className="font-body text-base text-encre leading-relaxed space-y-4 max-w-3xl">
          <p>
            Le modèle compare deux répartitions d&apos;un même produit, à
            l&apos;<strong>état final</strong>. La réforme défendue ici arrête en
            outre les positions suivantes, que le modèle ne simule pas&nbsp;:
          </p>
          <ol className="list-decimal pl-5 space-y-2">
            <li>
              <strong>Montée en charge sur cinq ans.</strong> Chaque année,
              20&nbsp;% de l&apos;assiette bâtie bascule vers l&apos;assiette
              terrain (taux scindé transitoire)&nbsp;; la TVTN est complète la
              cinquième année. Les résultats publiés décrivent cette cinquième
              année.
            </li>
            <li>
              <strong>Protections existantes maintenues.</strong> Les
              dégrèvements et exonérations sous conditions de ressources (CGI,
              art. 1390, 1391, 1391&nbsp;B, 1391&nbsp;B&nbsp;ter) restent en
              vigueur.
            </li>
            <li>
              <strong>Report de paiement plafonné selon le revenu.</strong> Un
              propriétaire occupant dont la cotisation dépasse un plafond
              rapporté à son revenu peut différer le supplément jusqu&apos;à la
              vente ou la succession, la créance étant garantie par une sûreté
              sur le bien (une hypothèque légale du Trésor, par exemple). Le
              seuil et le plafond restent à arrêter.
            </li>
            <li>
              <strong>Réforme coordonnée des droits de succession.</strong> Le
              report doit aller de pair avec une réforme des droits de
              succession&nbsp;: sans elle, l&apos;impôt ne fait que changer de
              poche — l&apos;occupant ne le ressent pas, les héritiers
              l&apos;acquittent sur la succession — et l&apos;incitation à
              mobiliser le sol est largement diluée.
            </li>
            <li>
              <strong>Logement social&nbsp;: extinction des exonérations.</strong>{" "}
              Les exonérations de 15 à 25&nbsp;ans (art. 1384&nbsp;A et
              1384&nbsp;C) et les abattements en quartier prioritaire
              (art. 1388&nbsp;bis) en cours sont maintenus jusqu&apos;à leur
              terme&nbsp;; aucun nouveau n&apos;est accordé. Le modèle montre
              l&apos;état après leur extinction&nbsp;: pendant la transition, les
              bases encore exonérées restent hors assiette et leur part de
              l&apos;impôt est portée par les autres contribuables, comme
              aujourd&apos;hui.
            </li>
          </ol>
        </div>
      </section>

      {/* ── Section (a) : Imputation ──────────────────────────────────── */}
      <section className="mb-12">
        <h3 className="font-display text-xl font-medium text-marine mb-4">
          Comment la valeur du sol est imputée
        </h3>
        <div className="font-body text-base text-encre leading-relaxed space-y-4 max-w-3xl">
          <p>
            La France ne dispose d&apos;aucune évaluation officielle séparée
            du terrain et du bâti parcelle par parcelle. La valeur du sol est
            donc <strong>imputée</strong> à partir de données ouvertes
            exclusivement, selon une méthode en deux temps :{" "}
            <em>classer, puis valoriser</em>.
          </p>

          <p>
            <strong>Pour chaque parcelle bâtie,</strong> on estime d&apos;abord
            la valeur du bâtiment — coût de remplacement déprécié : surface
            habitable (emprise au sol × nombre d&apos;étages, ramenée à la
            surface habitable) × coût de construction au m² habitable ×
            coefficient de dépréciation linéaire calculé à partir de
            l&apos;année de construction (celle des Fichiers fonciers, publiée
            par la Base de données nationale des bâtiments ; à défaut, celle
            des diagnostics énergétiques DPE). Là où les prix du quartier
            dépassent nettement le coût de reconstruction, le bâti est
            entretenu et rénové en continu : un immeuble ancien y est
            valorisé comme s&apos;il avait au plus une trentaine
            d&apos;années (« âge effectif »), avec une transition progressive
            selon le niveau de prix des parcelles bâties de l&apos;IRIS. On soustrait ensuite cette
            valeur bâtie à la valeur de marché estimée par régression
            hédonique sur les ventes DVF des cinq dernières années. Le
            résiduel donne la valeur du sol de chaque quartier (IRIS), prise
            dans son ensemble.
          </p>

          <p>
            <strong>Le sol est ensuite évalué comme s&apos;il était nu.</strong>{" "}
            La TVTN, comme tout impôt sur la valeur du sol, taxe le terrain à
            l&apos;usage que permet l&apos;urbanisme, non au bâtiment qui
            s&apos;y trouve : ainsi
            le font l&apos;Allemagne (valeurs foncières de référence par zone),
            le Bade-Wurtemberg depuis 2025, le Danemark ou la Nouvelle-Galles
            du Sud. Or
            le résiduel suit la surface bâtie : une maison basse y reçoit une
            fraction du terrain d&apos;un immeuble posé sur une parcelle
            identique. Sur les ventes de maisons, le prix du terrain croît
            pourtant avec la surface de la parcelle, et non avec celle de la
            maison. Dans chaque quartier, le sol est donc réparti à nouveau
            selon la surface de chaque parcelle et la densité que permet sa
            zone du PLU, <strong>quoi qu&apos;il y soit construit</strong> :
            deux parcelles identiques d&apos;une même zone ont le même sol,
            qu&apos;y soit posée une maison ou un immeuble. Les règles
            d&apos;urbanisme n&apos;étant pas publiées en données structurées,
            cette densité permise est approchée par le quart le plus dense de
            ce qui est bâti dans la zone, et la valeur du sol croît comme sa
            racine carrée, comme dans les barèmes allemands. Dans les zones
            d&apos;habitat individuel, la surface au-delà de deux parcelles
            types compte pour un quart ; en zone agricole ou naturelle, où
            l&apos;on ne peut guère construire au-delà de l&apos;existant, seule
            une cour autour du bâtiment compte. Le sol passe ainsi des
            immeubles denses aux parcelles peu bâties : à Villeurbanne, les
            maisons paient au total +127&nbsp;%, les grands immeubles
            &minus;20,5&nbsp;%. Deux éléments reflètent encore l&apos;usage
            actuel : le total foncier de chaque quartier, tiré des prix de
            marché de ce qui y est bâti, et le prix du sol des entrepôts et
            hangars, plus bas que celui des terrains à bâtir, qui suit le type
            de bâtiment plutôt que le zonage. Les très grands sites non
            résidentiels (aérogare, centre commercial, campus de bureaux) sont
            évalués comme un terrain nu voisin de même taille, au tarif réduit
            du foncier d&apos;activité là où la zone y est dédiée : les répartir
            avec le reste du quartier reportait leur valeur sur leurs voisins.{" "}
            <strong>Limite :</strong> la valeur du site ne peut pas se vérifier
            sur les ventes de biens bâtis, qui reflètent ce qui est construit.
            Les seules preuves directes sont les rares ventes de terrains à
            bâtir nus et les ventes de biens destinés à la démolition, que les
            données ouvertes ne permettent guère de repérer. Là où les terrains
            nus se vendent en nombre (Montreuil, Roubaix), le terrain des
            maisons au m² en est proche ; les paramètres, eux, sont empruntés à
            des barèmes et à des études, non estimés sur les ventes
            françaises.
          </p>

          <p>
            <strong>Pour les parcelles non bâties,</strong> la méthode commence
            par lire le zonage du Plan Local d&apos;Urbanisme (GPU, via le
            Géoportail de l&apos;Urbanisme) et, en zone urbaine, la vocation
            déclarée de chaque zone (code CNIG ou libellé long, complétés par la
            BD TOPO là où le plan est muet). Les parcelles constructibles
            urbaines d&apos;habitat et d&apos;activité sont ensuite valorisées à
            la <strong>valeur du site</strong>, sur la même surface que le
            terrain bâti de leur quartier et de leur zone (×&nbsp;0,45 ou 0,35
            pour le foncier d&apos;activité ; les bandes et délaissés comptent
            au poids d&apos;un jardin) ; les espaces ouverts urbains (parcs
            urbains, cimetières, terrains de sport) restent dans la réforme mais
            sont valorisés au barème SAFER du terrain naturel. Les terres
            agricoles ou naturelles sont valorisées au barème SAFER (prix au m²
            par département).{" "}
            <strong>Les terres agricoles et naturelles non bâties</strong>{" "}
            (zones A et N du PLU), de faible valeur au regard du reste
            (environ 3,5&nbsp;% de la base à l&apos;échelle nationale), sont
            ensuite exclues de la réforme : elles continuent de payer la taxe
            foncière sur les propriétés non bâties actuelle, avec ses
            exonérations, et ne prennent aucune part du nouvel impôt. Elles ne
            figurent donc pas dans les résultats publiés. Le terrain
            constructible non bâti est, lui, bien entendu compris dans la
            réforme : l&apos;inciter à être bâti en est l&apos;un des
            principaux objets. Il en va de même d&apos;une parcelle non bâtie
            dont le zonage n&apos;est pas connu (valorisée au barème
            agricole).
          </p>

          <p>
            <strong>Ce que le non-bâti paie aujourd&apos;hui.</strong> La
            réforme remplace la taxe foncière sur les propriétés non bâties, et
            sa taxe additionnelle, sur les terrains autres qu&apos;agricoles.
            Leur produit s&apos;ajoute donc aux recettes maintenues constantes
            dans chaque commune : de 0,02&nbsp;% à 2,9&nbsp;% de la taxe
            foncière bâtie selon la commune. Aucune statistique publique ne
            sépare les terrains agricoles des autres ; nous reconstituons ce
            partage à partir de la taxe additionnelle, qui ne frappe que les
            terrains non agricoles. Les valeurs cadastrales de ces terrains,
            fixées en 1961, ne sont pas publiques : le montant est réparti
            selon la surface entre les terrains nus et le terrain des maisons
            au-delà de 500&nbsp;m², que l&apos;administration impose comme
            terrain d&apos;agrément. La variation affichée pour le terrain nu
            est donc une moyenne communale, et non celle d&apos;un terrain
            donné. Elle est forte en proportion parce que l&apos;impôt actuel
            est très faible, et elle surestime sans doute la hausse des vrais
            terrains à bâtir : beaucoup de petites parcelles non bâties (voies
            privées, cours, délaissés) ne paient probablement rien
            aujourd&apos;hui.
          </p>

          <p>
            <strong>Le foncier public exonéré</strong> (ministères, hôpitaux
            publics, écoles, mairies, parcs…) ne paie pas la taxe foncière
            aujourd&apos;hui et n&apos;en paierait pas davantage dans la
            simulation. Il est repéré grâce aux fichiers de la DGFiP sur les
            biens des personnes morales, selon une règle prudente : une
            parcelle n&apos;est retenue que si tous ses titulaires de droits
            sont des personnes publiques en pleine propriété, sans bail ni
            copropriété. À Paris, ces parcelles portaient 4,9&nbsp;% du produit
            que le modèle leur attribuait auparavant ; ce montant est désormais
            réparti sur les parcelles réellement imposables. Les associations,
            fondations et établissements privés à but non lucratif ne sont pas
            exclus : ils paient la taxe foncière aujourd&apos;hui et le modèle
            taxe leur sol comme celui de tout propriétaire.{" "}
            <strong>Les bâtiments agricoles</strong> (serres, granges, silos,
            étables) sont eux aussi exonérés de taxe foncière bâtie, à raison
            de leur usage et non de leur propriétaire&nbsp;: le modèle les
            repère par l&apos;usage « Agricole » de la BD TOPO ou, pour les
            hangars sans usage renseigné, par leur situation en zone agricole
            ou naturelle du PLU, et une parcelle qui ne porte que de tels
            bâtiments est traitée comme une terre agricole non bâtie, donc
            exclue de la réforme si elle est en zone A ou N (Périgny,
            commune des serres, passe ainsi de 41,8&nbsp;% à 47,9&nbsp;% de
            part foncière).
          </p>

          <p>
            <strong>Le logement social.</strong> Un logement social récent est
            aujourd&apos;hui exonéré de taxe foncière pendant 15&nbsp;ans, ou
            25&nbsp;ans pour les opérations financées depuis juillet 2004, à
            compter de l&apos;année qui suit son achèvement ou son achat
            (art. 1384&nbsp;A et 1384&nbsp;C du CGI) ; en quartier prioritaire,
            ceux qui paient l&apos;impôt bénéficient d&apos;un abattement de
            30&nbsp;% (art. 1388&nbsp;bis). Le produit de taxe foncière des
            communes exclut déjà ces bases : le modèle répartit donc l&apos;impôt
            actuel sur la seule surface imposable. Il repère les parcelles des
            bailleurs sociaux (organismes HLM et SEM) dans les fichiers des
            personnes morales de la DGFiP, et y rattache, par leur adresse, les
            logements du répertoire des logements locatifs des bailleurs sociaux
            (RPLS au 1er janvier 2025, SDES), qui donne pour chacun son
            financement, ses dates d&apos;achèvement, d&apos;entrée dans le
            patrimoine et de convention, et son quartier prioritaire. Un logement
            conventionné financé par un prêt aidé (PLAI, PLUS, PLS) est compté
            exonéré s&apos;il est entré dans le parc social depuis 2010, ou depuis
            2005 avec une convention postérieure à juin 2004 ; un logement passé
            d&apos;un bailleur social à un autre ne rouvre pas d&apos;exonération.
            À Montreuil, 23,7&nbsp;% des logements sociaux sont ainsi exonérés en
            2025, à Villeurbanne 25,3&nbsp;%, dans la fourchette de 20 à
            25&nbsp;% estimée à l&apos;échelle nationale. La réforme n&apos;en
            accorde plus et laisse celles en cours s&apos;éteindre ; le modèle
            montre l&apos;état final, sans elles (voir{" "}
            <Link href="/exonerations-protections" className="underline">
              Exonérations et protections
            </Link>
            ). La taxe foncière n&apos;étant pas récupérable sur les locataires,
            la variation pèse sur le bailleur : les parcelles détenues
            principalement par des bailleurs sociaux forment une catégorie à part
            et n&apos;entrent dans aucun chiffre par ménage. Cette catégorie
            n&apos;est publiée que si au moins trois bailleurs en détiennent les
            parcelles et qu&apos;aucun n&apos;en porte plus de 85&nbsp;% de
            l&apos;impôt, pour qu&apos;aucun chiffre ne décrive un bailleur
            identifiable. Limites : les logements sont placés par point
            d&apos;adresse, les logements-foyers et résidences sociales manquent au
            RPLS, et la majoration environnementale de cinq ans n&apos;est pas
            observable.
          </p>

          <p>
            <strong>Ce que paierait le foncier public.</strong> La réforme
            conserve l&apos;exonération actuelle. Si le sol public était taxé
            comme le sol privé, il paierait environ 10&nbsp;Md€ par an au taux
            national du scénario&nbsp;1 (terrains bâtis des administrations
            publiques&nbsp;: 941&nbsp;Md€ fin 2025, INSEE). À rendement égal,
            l&apos;inclure ferait baisser l&apos;impôt de tous les autres
            propriétaires de 13&nbsp;%. Mais les trois quarts de ce sol
            appartiennent aux collectivités locales&nbsp;: l&apos;essentiel de
            ces montants irait d&apos;une commune ou d&apos;un département à
            lui-même. Seule la part de l&apos;État et de ses opérateurs, environ
            un quart, serait un vrai transfert vers les budgets locaux.
          </p>

          <p>
            <strong>Entrepôts, ateliers et autres locaux d&apos;activité.</strong>{" "}
            Chaque bâtiment est classé d&apos;après la BD TOPO : hangar,
            atelier, grande surface, bureaux, hangar agricole, serre, salle de
            sport, annexe, lieu de culte ou logement. Chaque type a son propre
            coût de construction, exprimé en proportion de celui du logement
            collectif (un entrepôt coûte environ le quart d&apos;un immeuble au
            m², des bureaux environ 80&nbsp;%), hors TVA pour les entreprises
            qui la récupèrent, ainsi que sa propre durée de vie (40 ans pour
            un entrepôt, 60 pour des bureaux, 80 pour le logement). Un
            entrepôt ou une grande surface se vend rarement : on ne peut donc
            pas lui appliquer le prix au m² des appartements. Les parcelles
            dont le plus grand bâtiment est de ce type sont évaluées comme le
            font les experts pour les biens sans marché, par la méthode
            « sol + construction » : le bâtiment à son coût de reconstruction
            déprécié, le terrain au prix local des terrains à bâtir, réduit
            pour le foncier d&apos;activité (× 0,45 autour de Paris et
            ailleurs, × 0,35 autour de Lyon, d&apos;après les ventes de terrains
            d&apos;activité enregistrées dans DVF). Hors zone urbaine, seule
            une cour autour du bâtiment est comptée comme terrain à bâtir, le
            reste comme terre agricole. Les bureaux, qui se vendent, restent
            évalués par le résiduel. Ces coûts reposent sur un seul guide
            professionnel et sont à ±&thinsp;25&nbsp;% près.
          </p>

          <p>
            Cette approche <em>classer-puis-valoriser</em> remplace une
            méthode antérieure qui appliquait une part foncière uniforme à
            toutes les parcelles — source d&apos;artefacts importants dans
            les communes rurales. Désormais, l&apos;essentiel de la valeur du
            sol provient du foncier urbain constructible. Valorisé au barème
            SAFER, le foncier agricole et naturel ne pesait qu&apos;une fraction
            infime de l&apos;assiette (environ 0,6&nbsp;% à Cahors) ; il est
            maintenant hors de la réforme.
          </p>

          <div className="border-l-4 border-lisere pl-5 text-sm text-gris">
            <strong className="font-semibold text-encre">
              Bande de sensibilité : coût du bâti ±&thinsp;20&nbsp;%.
            </strong>{" "}
            Le sol des parcelles bâties est ce qui reste de la valeur de marché
            une fois le bâti déduit, quartier par quartier : le coût du bâti
            est donc la principale incertitude sur sa valeur. Tous les
            résultats de titre sont accompagnés d&apos;une fourchette où ce
            coût est relevé ou abaissé de 20&nbsp;% ; le sol bâti de chaque
            quartier baisse ou monte d&apos;autant, le terrain non bâti, évalué
            sur les ventes de terrains, ne bouge pas. Avec un impôt sur le seul
            sol, faire varier toute la valeur du sol dans la même proportion ne
            changerait aucun avis d&apos;imposition : la fourchette porte donc
            sur ce qui en change la répartition. Elle ne couvre pas la
            répartition du sol entre parcelles d&apos;un même quartier, selon la
            densité permise, autre source d&apos;incertitude. Cette bande
            n&apos;est pas une correction — c&apos;est une mesure explicite de
            l&apos;incertitude.
          </div>
        </div>
      </section>

      <section aria-labelledby="decomposition" className="mb-12 border-t border-lisere pt-10">
        <h3 id="decomposition" className="font-display text-xl font-medium text-marine mb-4">
          Révision des valeurs locatives ou TVTN : séparer les effets
        </h3>
        <div className="font-body text-base text-encre leading-relaxed space-y-4 max-w-3xl">
          <p>
            La taxe foncière des logements repose encore sur des valeurs
            locatives de 1970. Leur révision, votée en 2020 et repoussée aux
            bases de 2031, redistribuerait à elle seule une partie de
            l&apos;impôt. Pour ne pas attribuer à la TVTN ce qu&apos;une
            simple mise à jour apporterait, chaque page de commune décompose
            la variation de chaque groupe en deux étapes, toutes deux à
            recettes constantes :
          </p>
          <ol className="list-decimal pl-6 space-y-2">
            <li>
              <strong>Les logements aux valeurs de marché.</strong> L&apos;impôt
              d&apos;aujourd&apos;hui, la part des logements étant répartie selon
              leur valeur de marché actuelle plutôt que selon leur surface. Les
              surfaces de commerces, de bureaux et d&apos;industrie gardent leur
              part : leurs valeurs ont été révisées en 2017, et la loi neutralise
              la part des logements dans chaque commune. Les exonérations restent
              celles d&apos;aujourd&apos;hui.
            </li>
            <li>
              <strong>Le passage à la TVTN</strong>, au même produit, qui met
              aussi fin aux exonérations des logements sociaux et à
              l&apos;abattement en quartier prioritaire. Nous ne publions pas
              ces deux effets séparément : dans les communes où peu de
              bailleurs sociaux sont exonérés, l&apos;écart entre eux
              révélerait l&apos;impôt de l&apos;un d&apos;entre eux.
            </li>
          </ol>
          <p>
            Chaque étape est exprimée en % de l&apos;impôt actuel du groupe :
            les deux s&apos;additionnent à sa variation totale. Les loyers
            variant moins que les prix d&apos;un quartier à l&apos;autre (le
            rendement locatif brut baisse quand le prix monte), la valeur au
            m² y entre atténuée : une hausse de 10&nbsp;% du prix au m² compte
            pour environ 8&nbsp;% de valeur locative (Chapelle et Eyméoud,
            2022).
          </p>
          <div className="border-l-4 border-lisere pl-5 text-sm text-gris">
            <strong className="font-semibold text-encre">Une limite à garder en tête.</strong>{" "}
            Faute d&apos;accès aux valeurs locatives réelles, notre impôt
            d&apos;aujourd&apos;hui est réparti selon la surface, sans les
            coefficients de catégorie et de situation des valeurs de 1970. La
            première étape mesure donc le passage d&apos;une répartition selon
            la surface à une répartition selon la valeur : une approximation de
            la révision, non sa simulation. À titre de comparaison, l&apos;Institut
            des politiques publiques estimait que la révision baisserait de
            5,6&nbsp;% l&apos;impôt des logements des ménages les plus modestes
            et relèverait de 9&nbsp;% celui des plus aisés (20 grandes aires
            urbaines, hors Paris).
          </div>
        </div>
      </section>

      {/* ── Section : base foncière nationale ─────────────────────────── */}
      <section aria-labelledby="base-nationale" className="mb-12 border-t border-lisere pt-10">
        <h3 id="base-nationale" className="font-display text-xl font-medium text-marine mb-4">
          La base foncière nationale, comparée à Trannoy et Wasmer
        </h3>
        <div className="font-body text-base text-encre leading-relaxed space-y-4 max-w-3xl">
          <p>
            Les taux indicatifs des{" "}
            <Link href="/scenarios" className="text-marine underline underline-offset-2 hover:text-rouge">scénarios</Link>{" "}
            rapportent les recettes à remplacer à la valeur des terrains bâtis
            publiée par l&apos;INSEE dans les comptes de patrimoine (fin 2025),
            hors foncier public. Alain Trannoy et Étienne Wasmer donnent les
            mêmes chiffres pour 2019 (<em>Le grand retour de la terre dans les
            patrimoines</em>, 2022, tableau 2.1). Les deux séries ne sont pas
            directement comparables : depuis, l&apos;INSEE a révisé ses comptes
            (passage à la base 2020). Le chiffre de 2019 dans les comptes
            actuels permet de séparer cette révision de l&apos;évolution réelle.
          </p>
        </div>
        <div className="overflow-x-auto -mx-6 px-6 my-5 max-w-4xl">
          <table className="w-full min-w-[36rem] font-body text-sm border-collapse">
            <caption className="text-left text-xs text-gris mb-2">
              Terrains supportant des bâtiments, en milliards d&apos;euros courants
            </caption>
            <thead>
              <tr className="border-b-2 border-marine text-left text-xs uppercase tracking-wider text-gris">
                <th scope="col" className="py-2 pr-4 font-normal">Propriétaires</th>
                <th scope="col" className="py-2 pr-4 font-normal text-right">2019, Trannoy et Wasmer</th>
                <th scope="col" className="py-2 pr-4 font-normal text-right">2019, INSEE actuel</th>
                <th scope="col" className="py-2 pr-4 font-normal text-right">2025, INSEE</th>
                <th scope="col" className="py-2 font-normal text-right">2019→2025, hors inflation</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {[
                ["Base taxable (hors public)", "5 145", "5 457", "6 091", "−4 %"],
                ["dont sociétés", "1 503", "1 599", "1 901", "+2 %"],
                ["dont ménages et associations", "3 642", "3 858", "4 190", "−6 %"],
                ["Part des sociétés", "29,2 %", "29,3 %", "31,2 %", ""],
              ].map(([label, ...vals]) => (
                <tr key={label} className="border-b border-lisere">
                  <th scope="row" className="py-2 pr-4 text-left font-normal text-encre">{label}</th>
                  {vals.map((v, i) => (
                    <td key={i} className="py-2 pr-4 text-right last:pr-0">{v}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="font-body text-base text-encre leading-relaxed space-y-4 max-w-3xl">
          <p>
            La révision des comptes relève tous les secteurs d&apos;environ
            6&nbsp;% et n&apos;explique qu&apos;un tiers de l&apos;écart. Le
            reste est l&apos;évolution des prix entre 2019 et 2025 : hors
            inflation, le foncier des ménages a perdu 6&nbsp;%, celui des
            sociétés a conservé sa valeur. La part des sociétés dans la base
            a donc réellement augmenté, de 29 à 31&nbsp;%. Le taux à rendement
            égal du scénario&nbsp;1 aurait été d&apos;environ 1,06&nbsp;% en
            2019, contre 1,10&nbsp;% en 2025.
          </p>
          <p className="text-sm text-gris">
            Les comptes nationaux rangent parmi les sociétés les exploitations
            agricoles constituées en société : elles détiennent les trois
            quarts des terres cultivées. Ces terres sont hors de la réforme et
            ne figurent pas dans la base ci-dessus. Sources : INSEE, comptes de
            patrimoine, tableau 8.200 (2019 et 2025, base 2020) ; inflation :
            indice des prix à la consommation, INSEE.
          </p>
        </div>
      </section>

      {/* ── Section (b) : Validation table ───────────────────────────── */}
      <section className="mb-12 border-t border-lisere pt-10">
        <h3 className="font-display text-xl font-medium text-marine mb-2">
          « Confronter le modèle au réel »
        </h3>
        <p className="font-body text-sm text-gris max-w-2xl leading-relaxed mb-6">
          Ces contrôles sont des <strong>vérifications</strong>, jamais des
          cibles de calage : le modèle n&apos;a pas été ajusté pour les
          satisfaire. Les contrôles <em>indépendants</em> s&apos;appuient sur
          des sources extérieures au modèle ; les contrôles{" "}
          <em>qualité des données</em> comparent deux cartes du bâti produites
          indépendamment par des agences différentes.
        </p>

        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <caption className="sr-only">
              Contrôles de validation par commune et par benchmark
            </caption>
            <thead>
              <tr className="border-b-2 border-lisere">
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-6 w-28"
                >
                  Commune
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-6"
                >
                  Benchmark
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-6 w-36"
                >
                  Indépendance
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-6"
                >
                  Comparable (modèle)
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2"
                >
                  Statut
                </th>
              </tr>
            </thead>
            <tbody>
              {validationRows.map(
                ({ communeName, communeKey, isFirst, rowSpan, check }, idx) => (
                  <tr
                    key={`${communeKey}-${idx}`}
                    className="border-b border-lisere last:border-0"
                  >
                    {isFirst && (
                      <td
                        rowSpan={rowSpan}
                        className="py-3 pr-6 align-top font-display font-medium text-marine whitespace-nowrap"
                      >
                        {communeName}
                      </td>
                    )}
                    <td className="py-3 pr-6 text-encre align-top leading-snug">
                      {check.benchmark}
                    </td>
                    <td className="py-3 pr-6 text-gris align-top text-xs leading-snug">
                      {indepLabel(check.independence)}
                    </td>
                    <td className="py-3 pr-6 align-top">
                      <span className="font-body text-encre">
                        {comparableValue(check)}
                      </span>
                      {comparableLabel(check) && (
                        <span className="block text-xs text-gris mt-0.5 leading-snug">
                          {comparableLabel(check)}
                        </span>
                      )}
                    </td>
                    <td className="py-3 align-top">
                      <StatusBadge status={check.status} />
                      {check.note && (
                        <p className="text-xs text-gris mt-1.5 leading-relaxed max-w-[16rem]">
                          {check.note}
                        </p>
                      )}
                    </td>
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── Section (c) : Ingestion register ─────────────────────────── */}
      <section className="mb-12 border-t border-lisere pt-10">
        <h3 className="font-display text-xl font-medium text-marine mb-2">
          Registre d&apos;ingestion
        </h3>
        <p className="font-body text-sm text-gris max-w-2xl leading-relaxed mb-5">
          Le registre documente la couverture des données source pour chaque
          commune candidate. Un verdict{" "}
          <span className="font-semibold text-rouge">FAIL</span> signifie que
          la commune ne peut pas être modélisée par la présente méthode, avec
          la cause documentée.{" "}
          <span className="font-semibold text-amber-700">WARN</span> signifie
          une limitation qui ne bloque pas la modélisation mais doit être
          signalée.
            {(notInRegister.length > 0 || territoriesNotInRegister.length > 0) && (
              <>
                {" "}Il reste à compléter pour{" "}
                {notInRegister.length > 0 && listFr(notInRegister)}
                {notInRegister.length > 0 && territoriesNotInRegister.length > 0 && ", ainsi que pour "}
                {territoriesNotInRegister.length > 0 && (
                  <>
                    les autres communes {territoriesNotInRegister.length > 1 ? "des territoires" : "du territoire"}{" "}
                    {listFr(territoriesNotInRegister.map((n) => `«\u00a0${n}\u00a0»`))}
                  </>
                )}
                .
              </>
            )}
            {registerMembers.length > 0 && (
              <>
                {" "}Le tableau montre les communes qui ont leur propre page, et
                Mulhouse. Les {registerMembers.length} autres communes des territoires
                sont contrôlées de la même façon&nbsp;: {membersWithAlert} ont au moins
                une alerte, dont {membersWithoutIncomeChart} parce que les revenus par
                quartier y sont absents ou trop peu détaillés pour un graphique. Leur détail est dans le{" "}
                <a
                  href="https://github.com/alles-delenda-est/LVTShift/blob/main/lvtshift-fr/docs/INGESTION_REGISTER.md"
                  className="underline underline-offset-2"
                >
                  registre complet
                </a>
                .
              </>
            )}
            {registerDate && (
              <> État au {new Date(registerDate).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })}.</>
            )}
          </p>

        <div className="mb-6 border-l-4 border-rouge pl-5 max-w-2xl">
          <p className="text-sm text-encre leading-relaxed">
            <strong>Mulhouse — exclusion structurelle.</strong> Les ventes
            immobilières dans les départements 57, 67 et 68 (Alsace-Moselle)
            sont enregistrées au <em>Livre Foncier</em>, issu du droit local
            d&apos;origine germanique, et n&apos;alimentent pas le jeu de
            données DVF ouvert publié par le DGFiP. Sans données de ventes,
            aucun modèle hédonique ne peut être calibré et aucun prix de
            terrain à bâtir ne peut être établi.{" "}
            <strong>
              Mulhouse n&apos;est pas modélisable par cette méthode
            </strong>{" "}
            — ce n&apos;est pas une lacune transitoire corrigeable par un
            nouvel essai, c&apos;est une frontière structurelle. La seule
            piste serait une ingestion directe du Livre Foncier (DGFiP /
            ANCT).
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <caption className="sr-only">
              Registre d&apos;ingestion par commune
            </caption>
            <thead>
              <tr className="border-b-2 border-lisere">
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-6 w-32"
                >
                  Commune
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-4 w-24"
                >
                  Modélisable
                </th>
                <th
                  scope="col"
                  className="text-left text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-4 w-20"
                >
                  Verdict
                </th>
                <th
                  scope="col"
                  className="text-right text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 pr-4 w-16"
                >
                  Échecs
                </th>
                <th
                  scope="col"
                  className="text-right text-xs font-semibold uppercase tracking-[0.12em] text-gris pb-2 w-16"
                >
                  Alertes
                </th>
              </tr>
            </thead>
            <tbody>
              {registerRows.map((row) => {
                if (row.type === "main") {
                  const rc = row.rc;
                  const rowBg =
                    rc.verdict === "FAIL"
                      ? "border-rouge/20 bg-red-50/40"
                      : "border-lisere";
                  return (
                    <tr key={rc.commune_key} className={`border-b ${rowBg}`}>
                      <td className="py-2.5 pr-6 font-display font-medium text-marine">
                        {rc.name}
                      </td>
                      <td className="py-2.5 pr-4 text-encre">
                        {rc.modellable ? (
                          "oui"
                        ) : (
                          <span className="font-semibold text-rouge">non</span>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <VerdictBadge verdict={rc.verdict} />
                      </td>
                      <td className="py-2.5 pr-4 text-right">
                        {rc.n_fail > 0 ? (
                          <span className="font-semibold text-rouge">
                            {rc.n_fail}
                          </span>
                        ) : (
                          <span className="text-gris">0</span>
                        )}
                      </td>
                      <td className="py-2.5 text-right">
                        {rc.n_warn > 0 ? (
                          <span className="text-amber-600">{rc.n_warn}</span>
                        ) : (
                          <span className="text-gris">0</span>
                        )}
                      </td>
                    </tr>
                  );
                }

                // Detail row for WARN / FAIL checks
                const detailBg =
                  row.verdict === "FAIL"
                    ? "border-rouge/20 bg-red-50/40"
                    : "border-amber-100 bg-amber-50/30";
                const badgeCls =
                  row.ch.severity === "FAIL"
                    ? "bg-rouge/10 text-rouge"
                    : "bg-amber-100 text-amber-700";
                return (
                  <tr key={row.rowKey} className={`border-b ${detailBg}`}>
                    <td className="pt-0 pb-2.5 pl-4 pr-6" colSpan={2}>
                      <span
                        className={`inline-flex items-center px-1 py-0 text-[0.55rem] font-semibold uppercase tracking-wide mr-2 ${badgeCls}`}
                      >
                        {row.ch.severity}
                      </span>
                      <span className="text-xs text-encre">
                        {row.ch.message}
                      </span>
                    </td>
                    <td className="pt-0 pb-2.5 text-xs text-gris italic" colSpan={3}>
                      {row.ch.adaptation ?? ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── Section (d) : Honest limits ──────────────────────────────── */}
      <section className="mb-10 border-t border-lisere pt-10">
        <h3 className="font-display text-xl font-medium text-marine mb-4">
          Limites et réserves honnêtes
        </h3>
        <div className="space-y-7 max-w-3xl">
          {/* Today's-tax baseline: calibrated by tax group, with a range */}
          <div id="taxe-actuelle" className="border-l-4 border-lisere pl-5 scroll-mt-24">
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Taxe actuelle — calée sur les comptes officiels de chaque commune
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed mb-3">
              Pour savoir qui gagne et qui perd, il faut d&apos;abord savoir
              qui paie quoi aujourd&apos;hui. Le montant total de la taxe
              foncière de chaque commune est connu exactement, mais pas sa
              répartition entre logements, bureaux, commerces et usines : les
              valeurs locatives par local ne sont pas ouvertes. Le modèle
              reconstitue donc, pour chaque commune, la part de la taxe payée
              par trois groupes, à partir du recensement officiel des impôts
              locaux (REI, DGFiP) :
            </p>
            <ul className="font-body text-sm text-encre leading-relaxed list-disc pl-5 space-y-1.5 mb-3">
              <li>
                <strong>les établissements industriels</strong>, à partir de la
                compensation que l&apos;État verse aux communes depuis la
                division par deux de leurs valeurs en 2021 (loi de finances
                pour 2021, art. 29). Appliquée à toute la France, cette méthode
                retrouve exactement la part publiée par la Cour des comptes
                (5,7&nbsp;%) ;
              </li>
              <li>
                <strong>les locaux professionnels</strong> (bureaux, commerces,
                entrepôts), à partir de leur base de cotisation foncière des
                entreprises (CFE). La CFE n&apos;est payée que par les
                occupants : les locaux vides et certains occupants, comme les
                administrations, en sont absents. Brute, elle ne retrouve
                qu&apos;environ 40&nbsp;% de la part nationale des locaux
                professionnels mesurée par la Cour des comptes ; le modèle la
                multiplie donc par 2,5 ;
              </li>
              <li>
                <strong>les logements et le reste</strong>, qui paient le solde.
              </li>
            </ul>
            <p className="font-body text-sm text-encre leading-relaxed mb-3">
              Chaque groupe paie sa part, répartie ensuite entre ses bâtiments
              selon leur surface de plancher. Le résultat contredit ce que
              l&apos;on attendait : au m², les entreprises paient aujourd&apos;hui
              plus que les logements. Les valeurs industrielles comprennent
              les machines et installations fixes, et les locaux
              professionnels ont été réévalués sur les loyers de 2013, alors
              que les logements restent évalués sur ceux de 1970. La réforme
              déplace donc davantage la charge des entreprises vers les
              ménages. Dans le couloir chimique et industriel lyonnais, dans le
              cas central, elle fait baisser l&apos;impôt de l&apos;industrie
              et monter celui des ménages. Une seule commune fait exception à
              ce calage : Englos, dans la couronne de Lille. Après la
              multiplication par 2,5, les locaux professionnels y
              représenteraient plus de 100&nbsp;% de la taxe ; elle y est donc
              répartie selon la seule surface de plancher, sans distinguer les
              groupes.
            </p>
            <p className="font-body text-sm text-encre leading-relaxed mb-3">
              <strong>
                La part des locaux professionnels dans la taxe
                d&apos;aujourd&apos;hui est la principale source
                d&apos;incertitude sur les résultats par revenu.
              </strong>{" "}
              Un multiplicateur national unique ne peut convenir à chaque
              commune. Le site publie donc, à côté du cas central, une variante
              locale : la part des entreprises qu&apos;implique, commune par
              commune, la taxe d&apos;habitation de 2017, qui portait encore sur
              tous les logements occupés. Dans les grandes villes, elle est le
              plus souvent plus élevée que dans le cas central, et les ménages
              paient donc davantage. Pour les quartiers les plus modestes, l&apos;effet
              de la réforme est de {signedPct(parisPoorest.central)} à Paris dans
              le cas central et de {signedPct(parisPoorest.local)} dans la
              variante locale ; à Lyon, de {signedPct(lyonPoorest.central)} et de{" "}
              {signedPct(lyonPoorest.local)}. Dans les deux cas,
              les quartiers les plus aisés paient le plus. Les nouvelles cotisations
              sont les mêmes : seul le point de départ change. Seuls les
              Fichiers fonciers, qui donnent la valeur réelle de chaque local,
              trancheraient. La page de résultats présente les deux colonnes
              côte à côte dans le tableau «&nbsp;Incertitude sur la taxe
              actuelle des locaux professionnels&nbsp;».
            </p>
            <p className="font-body text-sm text-encre leading-relaxed mb-3">
              <strong>D&apos;où vient la variante locale.</strong>{" "}
              En 2017, la taxe d&apos;habitation portait encore sur tous les
              logements occupés, avec les mêmes valeurs locatives que la taxe
              foncière. Elle permet donc d&apos;estimer, commune par commune, la
              part des logements dans la base de la taxe foncière, et par
              différence celle des entreprises. Pour la France entière, cette
              estimation retrouve le chiffre de la Cour des comptes (environ un
              tiers pour les locaux professionnels et l&apos;industrie en
              2017). À Lyon et à Paris, elle donne environ 39&nbsp;% (sur la base
              de 2025), contre 29 et 26&nbsp;% dans le cas central et 11 à
              13&nbsp;% avec l&apos;ancienne borne basse (CFE brute) ; elle dépasse aussi le cas central dans{" "}
              {variant.above.length} des {variant.comparable} communes présentées individuellement
              {variant.notAbove.length > 0 && <> (elle ne le dépasse pas dans : {listFr(variant.notAbove)})</>}. Ces chiffres datent de
              2017 et restent approximatifs (environ 5&nbsp;points par commune),
              mais l&apos;ancienne borne basse, le cas où les logements de Lyon
              et de Paris payaient moins, paraissait invraisemblable en ville.
              Depuis le 31 octobre 2026, cette estimation locale la remplace.
            </p>
            <p className="font-body text-sm text-encre leading-relaxed">
              <strong>Les machines.</strong> Par choix, la réforme modélisée ne
              taxe que le sol : ni les bâtiments, ni les machines et
              installations fixes des usines, pour ne pas pénaliser
              l&apos;investissement. La taxe foncière d&apos;aujourd&apos;hui
              porte sur les deux. L&apos;impôt de l&apos;industrie, dont le
              foncier est souvent bon marché, baisse donc le plus souvent,
              parfois fortement.
            </p>
          </div>

          {/* Paris & Lyon, and the inner rings */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Paris, Lyon et leurs couronnes — comment ils sont modélisés
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed mb-3">
              Paris et Lyon publient leurs données cadastrales, de ventes (DVF),
              de diagnostics (DPE) et de revenus (IRIS) par arrondissement, mais
              la taxe foncière est votée et perçue par la commune entière (Paris
              75056, Lyon 69123 — et, à Lyon, une petite part par la Métropole).
              Les arrondissements sont donc assemblés en une seule commune et
              résolus avec un taux unique, comme l&apos;impôt réel : il
              n&apos;existe pas de produit fiscal par arrondissement.
            </p>
            <p className="font-body text-sm text-encre leading-relaxed">
              Les couronnes — « Paris extra-muros » (les 122 communes des
              Hauts-de-Seine, de la Seine-Saint-Denis et du Val-de-Marne) et
              « Lyon extra-muros » (les 57 autres communes de la Métropole de
              Lyon), « Lille et première couronne » (19 communes, Lille
              comprise) et « Brest et Brest métropole » (8 communes, Brest
              comprise) — ne sont pas modélisées comme un impôt métropolitain unique.
              Chaque commune est résolue séparément, à recettes constantes sur son
              propre produit, puis les résultats sont agrégés ; la bande de
              sensibilité est elle aussi recalculée commune par commune. Les
              quintiles de revenu y sont présentés selon deux classements. Le
              premier range les quartiers de toute la couronne ensemble : il
              mêle l&apos;effet de la réforme et les écarts entre communes
              riches et pauvres, puisque chacune garde son propre produit. Le
              second les range à l&apos;intérieur de chaque commune, là où
              l&apos;impôt est réparti, puis regroupe les résultats ; il laisse
              de côté les communes trop petites pour former cinq groupes. Les
              deux peuvent donner des résultats différents, voire de signe
              contraire : sur la page de résultats, chaque tableau et graphique
              indique le sien. La page d&apos;accueil, la page sur les
              exonérations et protections et le tableau sur l&apos;incertitude de
              la taxe actuelle utilisent le second. Montreuil, Villeurbanne, Lille et Brest figurent à la
              fois seules et dans leur couronne ; les totaux du panel ne les comptent qu&apos;une
              fois.
            </p>
            <p className="font-body text-sm text-encre leading-relaxed mt-3">
              <strong>Paris et la borne de 85&nbsp;%.</strong> Une règle de
              dépréciation purement liée à l&apos;âge ramenait un immeuble
              parisien d&apos;environ 95 ans, pourtant entretenu en continu, à
              25&nbsp;% de son coût de reconstruction — environ
              575&nbsp;€/m², face à un prix de vente médian d&apos;environ
              10&nbsp;860&nbsp;€/m². 95,5&nbsp;% des parcelles bâties
              parisiennes atteignaient alors le plafond de 85&nbsp;% : le
              partage terrain/bâti était fixé par la borne, pas mesuré. Avec
              la règle de l&apos;âge effectif décrite plus haut, une valeur de
              marché et une valeur du bâti calculées toutes deux sur la surface
              habitable, des coûts de construction recalés et une
              valorisation propre aux locaux d&apos;activité, la part
              foncière de Paris ressort à 75,1&nbsp;%, avec 3,6&nbsp;% des
              parcelles bâties dont le résiduel atteint le plafond : elle est
              désormais mesurée. Aucune commune n&apos;a plus de la moitié de
              ses parcelles bâties au plafond (Neuilly-sur-Seine en a le plus,
              18,7&nbsp;%). Lyon est à 59,9&nbsp;%. Le plafond ne borne plus
              que le résiduel, qui fixe le total de sol de chaque quartier :
              le sol de chaque parcelle, évalué comme s&apos;il était nu, peut
              ensuite le dépasser. Les prix de vente sont d&apos;abord ramenés en euros 2025 par
              l&apos;indice Notaires-INSEE le plus local (appartements
              parisiens, départements de petite couronne, agglomération
              lyonnaise…), ce qui retire le pic de 2021–2022.
            </p>
          </div>

          {/* Income groups */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Groupes de revenu — totaux et ménages, pas parcelles
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              Pour chaque quintile de revenu, la barre donne la variation de
              l&apos;impôt payé par l&apos;ensemble des logements du groupe, et
              le losange celle du ménage type : chaque parcelle y compte autant
              de fois qu&apos;elle a de logements. Une simple médiane par
              parcelle compterait un immeuble de 200 logements une seule fois,
              comme une maison. À Villeurbanne, elle montrerait les quartiers
              les plus modestes en forte hausse (+23,7&nbsp;%), alors que leur ménage
              type paie 23,7&nbsp;% de moins : les grands immeubles, où vivent la
              plupart de leurs ménages, sont les plus gagnants. Le groupe paie
              pourtant 2,7&nbsp;% de plus au total, la hausse se concentrant sur
              ses maisons et petits immeubles. Le nombre de logements vient
              de la BD TOPO de l&apos;IGN ; il est estimé pour 5 à 11&nbsp;% des
              parcelles résidentielles qui n&apos;en ont pas.
            </p>
          </div>

          {/* Mulhouse */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Mulhouse — non-modélisable (Alsace-Moselle)
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              Les départements 57 (Moselle), 67 (Bas-Rhin) et 68 (Haut-Rhin)
              relèvent d&apos;un droit local hérité du code civil allemand :
              les ventes immobilières y sont transcrites au{" "}
              <em>Livre Foncier</em>, registre que le DGFiP ne verse pas au
              jeu de données DVF ouvert. Sans données de ventes, la régression
              hédonique est impossible et aucune valeur de terrain à bâtir ne
              peut être établie. Mulhouse est documentée dans le registre
              comme une frontière structurelle — pas une lacune transitoire
              corrigeable par un nouvel essai ou un meilleur accès réseau.
            </p>
          </div>

          {/* Construction cost caveat */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Coûts de construction et surface habitable
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              Les coûts de construction de Paris (2&thinsp;650&thinsp;€/m²),
              de la petite couronne (2&thinsp;400&thinsp;€/m²), de Lyon et
              Villeurbanne (2&thinsp;000&thinsp;€/m²) et de la couronne
              lyonnaise (1&thinsp;850&thinsp;€/m²) sont calés sur le coût du
              bâtiment des logements sociaux neufs publié par le ministère
              (DHUP/SISAL), ramené en euros 2025 par l&apos;indice BT01 :
              bâtiment seul, par m² de surface brute, honoraires et TVA
              compris. Ce coût étant celui du logement collectif, les maisons
              de ces territoires ont leur propre coût, tiré de l&apos;enquête
              du SDES sur le prix des maisons individuelles neuves (EPTB
              2024) : 2&thinsp;300&thinsp;€/m² à Paris, 2&thinsp;100 en
              petite couronne, 2&thinsp;400 à Lyon et Villeurbanne,
              2&thinsp;250 dans la couronne lyonnaise. Une maison y coûte donc
              moins cher à reconstruire qu&apos;un appartement autour de
              Paris, mais plus cher autour de Lyon, où les maisons neuves de
              l&apos;enquête sont probablement plus souvent construites sur
              mesure : les chiffres lyonnais sont les plus fragiles. Les dix
              territoires ajoutés en décembre 2026 (de Lille à
              Équennes-Éramecourt) suivent la même méthode : par exemple
              1&thinsp;950&thinsp;€/m² pour un appartement et 2&thinsp;100
              pour une maison à Lille, 2&thinsp;100 et 2&thinsp;400 à Brest. Les
              autres communes du panel gardent un coût unique, aux valeurs
              pilotes (de 1&thinsp;600&thinsp;€/m² à Figeac à
              1&thinsp;900&thinsp;€/m² à Grenoble et Annemasse). Les prix
              DVF étant exprimés au m² habitable, la valeur de marché et la
              valeur du bâti sont toutes deux calculées sur la surface
              habitable, estimée à 64&nbsp;% (appartements) et 61&nbsp;%
              (maisons) de la surface emprise × étages, ratios mesurés sur 35
              communes. Quand la BD TOPO ne donne pas le nombre
              d&apos;étages, il est déduit du type de bâtiment : un seul
              niveau, quelle que soit la hauteur, pour les hangars,
              entrepôts et grandes surfaces, les serres, les annexes, les
              constructions légères et les bâtiments agricoles, sportifs ou
              religieux ; la
              hauteur divisée par 3,5&nbsp;m pour les autres bâtiments
              commerciaux de plus de 7&nbsp;m ; la hauteur divisée par
              3&nbsp;m pour le logement. Le maillon le moins sûr est le rapport entre surface
              habitable et surface brute sous-jacent aux coûts : un écart de
              0,05 déplace la valeur bâti d&apos;environ 7&nbsp;%, qui se
              reporte sur le résiduel foncier. La part foncière imputée sort de la
              fourchette 40–65&nbsp;% dans {band.above + band.below} des {band.of} communes modélisées
              ({band.above} au-dessus, dont Paris et La Rochelle, et {band.below} en dessous, dont
              Cahors). Cette fourchette est un
              repère à l&apos;échelle d&apos;une métropole, pas un test que
              chaque commune devrait passer : les communes limitrophes de Paris
              (75&nbsp;%) se situent naturellement entre 65 et 75&nbsp;%, comme
              les quartiers d&apos;affaires de premier rang. Les bureaux restent
              valorisés au prix de vente des logements, faute d&apos;une
              surface de prix propre aux locaux professionnels. La bande
              de sensibilité sur le coût du bâti encadre cette incertitude dans
              tous les résultats publiés : chiffres clés, catégories de bien
              et quintiles de revenu, où elle apparaît en traits fins autour
              de chaque barre.
            </p>
          </div>

          {/* Small commune quintile gap */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Petites communes — analyse par quintile de revenu non publiée
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              L&apos;analyse distributive par quintile de revenu repose sur les
              données Filosofi (INSEE) à l&apos;échelle des IRIS. Dans les
              communes disposant de peu d&apos;IRIS distincts —{" "}
              {listFr(noQuintiles)} — le nombre de revenus IRIS distincts est
              insuffisant pour former cinq quintiles stables : il en faut au
              moins dix, soit deux par quintile. Pour ces
              communes, l&apos;exportateur émet{" "}
              <code className="text-xs font-mono bg-lisere px-1">null</code>{" "}
              pour la décomposition par quintile, et aucun graphique de revenu
              n&apos;est publié.
            </p>
          </div>

          {/* General-equilibrium tax capitalization */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Capitalisation fiscale
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              Les prix DVF observés (2021–2025) capitalisent le régime fiscal actuel
              (imposition quasi nulle du terrain nu, forte taxation du bâti). Après le
              basculement de la taxe foncière sur le sol (à l&apos;échelle nationale,
              environ 43&nbsp;Md€ pour la seule TFPB, et de 67 à 82&nbsp;Md€ dans les
              scénarios nationaux), le prix du terrain
              baisserait par capitalisation&nbsp;:{" "}
              <span className="whitespace-nowrap">
                <em>V&prime;</em> = (<em>R</em> &minus; <em>T</em>) / <em>r</em>
              </span>{" "}
              (avec <em>R</em> la rente foncière annuelle brute, <em>T</em>{" "}
              l&apos;impôt annuel en euros et <em>r</em> le taux de capitalisation),
              soit{" "}
              <span className="whitespace-nowrap">
                <em>V&prime;</em> = <em>R</em> / (<em>r</em> + <em>&tau;</em>)
              </span>{" "}
              pour un taux <em>&tau;</em> appliqué à la valeur après impôt. Le modèle,
              statique, ne simule pas cette baisse. Elle ne fausse pas, à elle seule,
              la répartition publiée&nbsp;: à produit constant dans chaque commune,
              avec un taux unique et un <em>r</em> uniforme, toutes les valeurs
              foncières de la commune baissent du même facteur{" "}
              <span className="whitespace-nowrap">
                <em>r</em> / (<em>r</em> + <em>&tau;</em>)
              </span>&nbsp;; la part de
              chaque propriétaire dans l&apos;impôt, donc sa cotisation, est
              inchangée, et seul le taux rapporté aux valeurs d&apos;après réforme
              serait plus élevé que le taux affiché. Les biais réels tiennent à ce que
              cette hypothèse simplifie&nbsp;: des taux de capitalisation qui
              diffèrent selon les quartiers ou les biens&nbsp;; une rente <em>R</em>{" "}
              elle-même relevée par la suppression de l&apos;impôt sur le bâti,
              inégalement selon les parcelles&nbsp;; et la part de l&apos;impôt actuel
              déjà capitalisée dans les prix observés, qui n&apos;est pas
              proportionnelle à la rente du sol (valeurs locatives de 1970). Une
              assiette en valeur vénale reste cohérente&nbsp;: l&apos;équation a une
              solution pour tout <em>&tau;</em>, l&apos;assiette se contracte sans
              disparaître et le même produit demande un taux plus élevé. La
              définir plutôt comme une <strong>valeur locative foncière</strong>{" "}
              (rente annuelle du sol), dans le prolongement de la valeur locative
              cadastrale et révisée périodiquement, est une option qui éviterait
              cette circularité&nbsp;; le choix reste ouvert.
            </p>
          </div>

          {/* Empirical p75 permitted density vs statutory PLU capacity */}
          <div>
            <h4 className="font-body text-sm font-semibold text-encre uppercase tracking-[0.1em] mb-1.5">
              Densité permise empirique et gabarit légal du PLU
            </h4>
            <p className="font-body text-sm text-encre leading-relaxed">
              Les règles de hauteur, de retrait et d&apos;emprise au sol (CES)
              n&apos;étant pas numérisées de manière homogène et exploitable par machine
              dans le Géoportail de l&apos;Urbanisme (GPU) pour toutes les communes, la
              densité permise par zone (notée <em>k<sub>z</sub></em> dans la
              documentation technique) est estimée par le
              75<sup>e</sup>&nbsp;centile (3<sup>e</sup>&nbsp;quartile) de la densité
              bâtie existante dans chaque zone du PLU. Dans les secteurs récemment
              ouverts à la densification où la plupart des parcelles portent encore des
              maisons de plain-pied ou R+1, ce 75<sup>e</sup>&nbsp;centile empirique
              sous-estime les droits à construire légaux du PLU&nbsp;; l&apos;intégration
              future d&apos;enveloppes réglementaires normalisées (GPU / BDNB) permettra
              une mesure directe du gabarit légal.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

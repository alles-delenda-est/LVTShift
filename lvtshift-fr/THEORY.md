# THEORY — LVTShift-FR

## Problem thesis

France taxes property (taxe foncière, TFPB) on 1970-era cadastral rental values
(VLC), and never assesses **land** and **building** separately. A Land Value Tax
(LVT) shift cannot be modelled off the shelf because its one indispensable input,
parcel land value, exists in no open dataset. The problem is **imputation under
transparency**: produce a land-value estimate per parcel from open data only,
honest about its error bars, credible enough to start a policy conversation.

## Operating theory

The leverage is **reuse, not reinvention**. The US `LVTShift` toolkit already
solves the fiscal mechanics: given per-parcel land value, improvement value and a
revenue target, it finds the revenue-neutral rates. So the French
problem reduces to *manufacturing LVTShift's input columns from French open data,
then calling its real solver unchanged*.

The pipeline is a value-decomposition chain, and the decisive discipline is that
**both sides of the land residual are measured in the same unit**:
- **habitable area** = measured habitable ÷ BD TOPO (footprint × storeys) ratio,
  0.64 for flats and 0.61 for houses (DPE habitable surfaces matched to BD TOPO
  buildings by RNB id, 35 communes). BD TOPO counts attics, raised basements and
  technical levels as storeys, so its area overstates even true gross area.
- **market value** = DVF hedonic €/m² (habitable) × habitable area. Sales are
  first brought to 2025 euros with the most local Notaires-INSEE index, one series
  per agglomeration (mixing a local flats series with a regional houses series
  created artefacts).
- **improvement value** = cost per habitable m² × habitable area × depreciation.
  Costs are calibrated per m² of true gross area and divided by the habitable ÷
  true-gross ratio they assume (0.71 flats, 0.82 houses); the land share then
  depends on that ratio, not on the measured one, which only sets euro levels.
  Each building type takes the cost of its own evidence: flats and other
  buildings the DHUP/SISAL collective social-housing cost (Paris 2 650, inner
  ring 2 400, Lyon 2 000, Lyon ring 1 850), houses the SDES EPTB new-house survey
  brought to a turnkey basis (Paris 2 300, inner ring 2 100, Lyon 2 400, Lyon
  ring 2 250), non-residential buildings a type-specific ratio to the collective
  cost, VAT excluded for businesses (warehouse 0.25, retail box 0.47, office
  0.83). Housing depreciation is market-conditional: where IRIS prices far exceed
  rebuild cost, effective age is capped at 30 years (maintained stock);
  housing ages come from the tax files (BDNB), one year per building group; before
  December 2026 nine tenths of housing carried its commune's median year. Other buildings
  have their own lives (sheds 40 years) and, undated, sit at mid-life.
- **land value** = classify-then-price, then **site value** for built land. The
  residual (market − building) sets each IRIS's land total only; within the
  IRIS that land is shared again by plot area × max(own, zone-typical
  floor-area ratio)^0.5, with surplus garden land in house zones at a quarter
  (beyond 5,000 m², a subdivision site: 0.75, net of roads) and only a yard
  in A/N zones. Building-less urban land takes its IRIS's rate and the same
  effective area as a built plot of its zone and size, so building does not
  change a plot's land value below the commune's 99th-percentile plot
  (residential plots are capped there; larger non-residential sites are valued
  as the vacant land beside them, since Brest airport's terminal had priced its
  whole neighbourhood, 2026-12-24); an AU site is valued as U land × 0.75, roads
  deducted once.
  An LVT taxes land as if vacant at its permitted use; the residual follows
  the floor area standing on the plot (current use). Built parcels dominated
  by sheds, retail boxes, farm, sports or garage buildings: they
  rarely sell and match no residential price, so they take depreciated
  replacement cost (land at the local building-plot price, × 0.45/0.35 for
  business land, building at depreciated cost). Building-less parcels are
  classified by legal constructibility (GPU zoning); in urban zones by the
  plan's stated use too, cross-checked with BD TOPO where the plan is silent
  (land_use.py, 2026-11-24): housing and business land are valued at site
  value like the built land of their IRIS and zone (business × 0.45/0.35),
  urban open space at the SAFER natural-land price, and A/N land at SAFER
  farmland prices. Unbuilt A/N land is then
  left out of the reform: it keeps today's TFPNB (decision D6, 2026-10-29).
  The TFPNB and TAFNB on the other unbuilt land are replaced (decision of
  2026-11-11): that amount, rebuilt from the REI, joins the levy and is
  today's tax on vacant plots and on houses' ground beyond five ares.
  That was nearly free in revenue terms (1 % of the levy in Cahors) but it
  changes the published picture in rural communes, where farmland parcels
  outnumbered the built stock and dominated "who pays more".
- **current tax** = the commune's real REI foncier-bâti produit, split between
  industrial establishments, professional premises and housing in the
  commune's official proportions (rebuilt from REI aggregates: the State's
  compensation for the 2021 industrial halving, and the CFE professional base
  scaled to the national total), then by floor area within each group; shops
  below flats count as professional. One commune, Englos, is shared by floor
  area alone: its estimated professional share would exceed 100 %. Public property obviously exempt under
  CGI 1382-1° (DGFiP *personnes morales* files, conservative ownership rule) and
  farm buildings under CGI 1382 6° (BD TOPO agricultural use, greenhouses, sheds
  in farmland zones) bear nothing today and nothing under the LVT. Social
  housing exempt today (CGI 1384 A/C: 15 or 25 years) bears nothing today and
  QPV-abated housing 70 %, as in the REI; the reform ends both, so social
  landlords pay like any owner (decision of 2026-11-03).

**Who bears a change decides where it is shown.** The TFPB on social housing is
not recoverable from tenants and social rents are capped, so its change falls on
the landlord, a business: those parcels form their own category, outside every
household and income figure, as businesses' premises already were.

**Part of the reform's effect is not the land tax's.** The headline result
(poorer neighbourhoods pay less) bundles three things: replacing a 1970 base
with current values, taxing land rather than buildings, and ending social
housing exemptions. The housing revision (RVLLH, due in the 2031 bases) would
deliver the first alone, so the TVTN can only claim what remains. Each commune
page now splits every group's change into two revenue-neutral steps, the
revision's stand-in and the TVTN (decision of 2026-11-11); the end of the
exemptions stays inside the second, because publishing it apart would reveal
what exempt social landlords would pay, one landlord's in small communes. The first step is measured against our floor-area
estimate of today, not the real 1970 values, so it is a stand-in for the
revision, with rents assumed to rise at 0.8 times prices.

**The tax is on land alone** (decision of 2026-11-11; a 4:1 split rate
before). That makes the land value's *relative* level, parcel to parcel, the
whole result: scaling all land by one factor changes no bill. So the old band
(land share ±10 points, uniform) became meaningless and was replaced by a
building-cost shock (±20 %) on each IRIS's built land, the error that does
move shares between neighbourhoods and between built and vacant land.

Each weak step is flagged in-band and every published figure carries that
band, so error propagates visibly rather than silently.

## Strategy

1. **Zero modification of upstream.** The French code lives in `lvtshift-fr/`
   and only imports `lvt`; upstream merges stay clean.
2. **Aggregate, never per-parcel, for publication.** Imputation error averages out
   by category and income group; individual bills do not. An aggregate-only guard
   and disclosure control (minimum group size, no dominant parcel) enforce it.
3. **Sensitivity as a first-class output.** The building-cost band is published for
   headlines, every category and every income quintile.
4. **The access argument.** Each open-data compromise maps to a Fichiers fonciers
   variable that would resolve it, so the demo is itself the case for access.
5. **Coverage is a finding.** `preflight.py` probes every source per commune and
   writes a register; a commune that cannot be modelled is documented, never
   dropped quietly.
6. **One change per PR, results regenerated on the combined stack.** Features
   that each move the published numbers are chained, not fanned out, so no
   branch's data silently contradicts another's.

## Key discoveries

- **The Paris "cap problem" was two artefacts, not a market fact.** First,
  straight-line depreciation treated maintained Haussmann stock as worn out (95.5 %
  of Paris's built parcels on the 85 % clip); the market-conditional effective age
  fixed that (34.8 % left). Second, market value multiplied a *habitable* price by
  an inflated BD TOPO area while building value used the same area, so both sides
  were overstated by different amounts. Putting both on habitable area and
  calibrating costs brought Paris to 74 % with only 3 % of built parcels at the
  clip: the land share is now measured, not set by the bound. With the
  non-residential fixes Paris is 76 %, Lyon 60 %, rings 65 % / 55 %; Gemini judges
  these consistent with French evidence.
- **A wrong-looking commune is not always the parameter it looks like.** House-
  heavy outer-ring communes sat at 33–38 % land share, which pointed at the house
  cost. A separate house cost was right (around Paris ~13 % cheaper per m² than a
  flat; around Lyon, surprisingly, ~20 % dearer) but moved them 2–4 points:
  houses were a third or less of their building value. Decomposing by category
  found three non-residential errors stacked on each other: tall single-storey
  sheds imputed as five storeys from their height (the Villepinte exhibition hall
  counted 828 000 m² of floor on a 165 000 m² footprint), farm greenhouses taxed
  and valued as housing, and every shed priced at the flat price and the housing
  cost. Fixed in turn, they lift Santeny 36 → 52 % and Vaujours 36 → 50 %.
- **The baseline error ran the other way from the one we expected.** Once
  industrial land was valued at business-land prices (Lyon ring €8.6bn → €3.8bn),
  industry's LVT share fell, and we and Gemini read the −55 % industrial cut as
  a floor-area baseline overstating what factories pay today. Calibrating the
  baseline to official REI shares showed the opposite: business pays *more* per
  m² than housing (fixed plant in art. 1499 values; professional premises on
  2013 rents vs housing on 1970 values), so the cut deepens (−63 %) and the
  Lyon ring's poorest fifth goes from −3.7 % to +0.6 %. Taxing plant moves this
  only 1–3 points across a ring (up to 14 in a single industrial commune): in an industrial corridor the LVT genuinely shifts tax from
  capital-heavy industry on cheap land to households. Expectations, including
  a reviewer's, are hypotheses to test against data.
- **Changing a variable's units silently retunes every rule calibrated on it**
  (the depreciation trigger per habitable m² halved Lyon's maintained weight).
- **The residual measured current use, not site value, and its house category
  was mostly not houses** (Nov 2026). Land = (price − cost) × floor area, so
  land tracked the building: on 8,591 DVF house sales the market's land rises
  with plot area (elasticity ≈ 0.46) and not with floor area, the model's the
  reverse. Separately, missing dwelling counts summed to zero, so unmatched
  buildings of any size were "houses" (80 % of Paris's house-category tax).
  The project lead chose site value as the concept. Its first forms each
  failed a data check: a concave power on capacity flattened land across
  parcels (houses +166 %), linear plot area let the largest plots absorb the
  pool (Cahors top decile +201 %), and a surplus-land discount applied in dense
  zones moved land from block plots to houses. Plattage evidence is about
  single-house plots, so the discount now applies in house-scale zones only;
  in A/N zones, where most of Cahors's largest house plots lie, only a yard
  counts, as already for sheds. Each fix came from looking at who gained, by
  plot-size decile and zone, not from the headline figures.
- **Parcels are not households.** A 200-flat block is one parcel, like a house.
  Parcel medians showed every Villeurbanne income quintile paying more while the
  poorest fifth as a group pays −7.9 % and its typical household −11.8 %, because
  the large blocks where most poorer households live gain the most. The site now
  shows group totals and a dwelling-weighted household median.
- **Pooling incomes across jurisdictions manufactures a false gradient.** Ranked
  ring-wide, the Lyon ring looks regressive; ranked within each commune it is
  progressive. Each commune keeps its own levy, so territories publish both views.
- **A tax left out of scope still has to be someone's bill today** (Nov
  2026). Vacant land showed a modelled tax of 0 because the TFPNB was "out of
  scope", while the national scenarios said the reform replaced it. Counting
  it turned a rise from nothing into a multiple (about ×3 to ×50 by commune):
  the 1961 cadastral values make today's tax tiny, so the multiple is large
  and the euros modest. A reviewer's confident explanation (a local surcharge)
  failed on the data; its side remark (large gardens pay this tax too) was the
  one that mattered, and moved a median of 37 % of the amount off vacant
  plots.
- **Ownership rules need the *right* holder, not every holder.** A domaine national
  is State property managed under droit Z by a public agency; reading the agency
  as a blocking owner kept Saint-Cloud's park taxable (23 % of its LVT levy).
  Social landlords likewise: the taxable holder of a unit is its lessee
  (emphyteuta, building lessee), not the commune owning the land.
- **A register's field means what its reporters typed, not what its dictionary
  says** (Nov 2026). The RPLS first-letting year looked like the way to tell a
  transfer between landlords (no new exemption) from a purchase (a new one). In
  Montreuil 1,167 "transfers" were financed by loans created after that year:
  some landlords report the building's first letting ever. The convention
  date, which follows the dwelling, separates the two cleanly (Montreuil's
  exempt share 16.8 % → 23.7 %, Villeurbanne's 27.7 % → 25.3 %, both inside
  the 20–25 % national estimate). Cross-check a date against another field
  that cannot predate it.
- **Paris and Lyon were a key mismatch, not a data gap**: arrondissements carry the
  data codes, the city carries the levy; one city-wide rate is solved. The inner
  rings are aggregates of per-commune solves, never a metropolitan tax.
- **The "owner-occupier pays less" message is half true.** Flats, whose land is
  shared in the copropriété, mostly pay less; the house on a valuable plot pays
  more. The determinant is the property's land share, not tenure — a framing
  decision for the domain expert, which the site states plainly.
- **External reviews must be checked against data.** Gemini reviews caught real
  errors (the surface-utile step, the stack fan-out) but also asserted things the
  data disproved (Saint-Cloud already exempt, Marnes-la-Coquette failing, wrong
  exemption counts); every claim is verified before it changes code or docs.

## Open questions / where the theory might break

- **Under a land-only tax, how land is shared within an IRIS is the result.**
  The site value shares each IRIS's land by plot area × the zone's
  reference floor-area ratio^0.5, at permitted use (decision of 2026-11-11;
  a plot's own density no longer counts). The exponent and the reference
  density, the 75th percentile of what is built in the zone standing in for
  what the PLU permits, now decide who pays between dense flats, houses on
  large plots and vacant land; the band does not cover them. Current use
  still sets each IRIS's land total and the business-land price of sheds.

- **How much of the progressivity is the revision's?** If the first step
  carries most of the fall for the poorest groups, the case for the TVTN
  rests on its incentive to build and on the end of exemptions, not on
  fairness. Our floor-area baseline has no location element, unlike the 1970
  values, so it may overstate the first step; the IPP's simulation (poorest
  decile −5.6 %, richest +9 %) is the external check. The rent-to-price
  elasticity (0.8) rests on one cross-commune study.

- **Site value cannot be checked against sales of built property**, which price
  what stands on the plot. The only direct evidence is rare vacant-plot sales
  and teardown sales, which open data do not flag (DVF would need linking to
  Sitadel demolition and building permits). Permitted density is not open data
  either: the zone's 75th-percentile realised density stands in, and θ = 0.5
  and the surplus rule are borrowed from German tables and French plot-sale
  studies, not estimated on French sales. Category results for houses and
  small buildings move most with these choices; income-fifth totals barely,
  as IRIS land totals are kept.

- **The habitable ÷ true-gross ratio behind the costs is now the main
  uncertainty** (0.71 flats, 0.82 houses): ±0.05 moves building value about ±7 %.
  The flats figure traces to the cost research's surface-utile conversion; the
  houses figure is a desk estimate.
- **The professional-premises share of today's tax is now the load-bearing
  uncertainty.** The open proxy (CFE base) misses vacant premises and non-CFE
  occupiers and captures ~40 % nationally; it is scaled ×2.5 to the Cour des
  comptes total. At the raw proxy (×1.0) every household quintile gains 10–15
  points more (Paris −27.6/+3.9 vs −17.4/+18.9). New bills are the same either
  way; only the starting point moves. One national multiplier cannot fit every
  commune; the per-parcel VLC in the Fichiers fonciers is the real fix.
- **Today's tax on unbuilt land is a commune total shared by area.** Its real
  split between parcels is not open data, many building-less parcels in towns
  are slivers or yards that may pay nothing, and quarries and rail land get no
  share. Vacant land's multiple is a commune average and probably overstates
  the rise of true building plots.
- **Social housing's exemptions rest on proxies.** The convention date stands in
  for the financing decision (15 or 25 years) and marks transfers; the RPLS has
  no parcel, so an estate's dwellings share one factor; foyers and résidences
  sociales are missing from it; the 5-year environmental extension and each
  landlord's QPV convention are not observable. Totals per commune are close;
  the split between an estate's parcels is not. Ending the exemptions on stock
  already exempt is a transition question the site raises but the model does
  not price (about €1.1–1.3 bn a year nationally, as large as the RLS).
- **Whether a reform should tax industrial plant is a policy choice.** Today's
  industrial base includes fixed installations; the model's building value counts
  only the shed. Estimated from REI under the former 4:1 split, adding plant moves industrial bills by 1–3 points
  across a ring, more in single industrial communes (Saint-Fons 8,
  Tremblay-en-France 12, Marcy-l'Étoile 14 at gross cost). The project lead
  has decided the reform taxes land alone, so neither buildings nor plant.
- **Non-residential costs rest on one commercial guide** scaled to our housing
  level (±25 %), the business-land ratio on 20–80 sales per area, and offices
  still read the residential price surface, which overstates distressed suburban
  office markets (La Défense). Mixed parcels follow their largest building.
- **The house cost rests on a survey of new catalogue houses.** The finishing-work
  uplift is a judgement, and Lyon coming out dearer than the Paris ring is
  probably a sample effect (bespoke Rhône houses vs outer-IdF catalogue houses).
  The ten territories added in December 2026 follow the same method; Grenoble,
  Annemasse, Roubaix, Cahors, Figeac, Sète and La Rochelle keep single pilot costs.
- **The 40–65 % band is a metro-wide reference, not a per-commune test.** 28
  communes now sit above it, nearly all contiguous to Paris (itself 75 %), where
  Gemini judges 65–75 % normal; 10 are below, six of them in the Brest métropole
  (sourced costs of December 2026). Neuilly (78 %) remains the one to check;
  dating each home brought Fleurieu-sur-Saône from 71 to 61 %.
- **Maintained-stock parameters are judgement calls** (30-year cap, 1.2–2.5 ramp),
  informed by the literature but not estimated; a DPE condition signal would ground
  effective age in the building rather than the neighbourhood price.
- **Building-less public and industrial land** is still priced as residential
  building land where the exemption rule does not reach it (Paris UV parks partly,
  Port Édouard Herriot); built industrial land now takes the business-land price.
- **Income data limits.** Filosofi 2021 is the last vintage, IRIS income exists only
  for communes of 5 000+ inhabitants, and small communes cannot form five quintiles,
  so no income chart is published for them.
- **Age data.** Tax-file years ignore renovation and hold about 10 points more
  pre-1946 housing than the census. DPE, which covers diagnosed dwellings only, still
  underlies the habitable-area measurement.

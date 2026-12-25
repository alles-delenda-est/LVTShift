# Construction costs for the ten December territories (2025 €)

> Research note, 23 December 2026. Its central values follow the method of `construction-costs-2025.md` (flats) and `house-costs-2025.md` (houses) for the ten territories added on 1 December 2026, whose costs had no source. The arithmetic is in `new_territory_costs_calc.py`; run it to reproduce every figure. **Adopted by the project owner on 23 December 2026.** The results quoted below are those of that day: they predate the rule for large non-residential sites (24 December 2026, METHODOLOGY §3.4), which moved Brest métropole most.

## Values

€ per m² of true gross floor area, building only, fees and 20 % VAT included, rounded to 50.

| Territory | Before (all buildings) | Flats (range) | Houses (range) |
|---|---|---|---|
| Lille | 1 850 | **1 950** (1 700–2 200) | **2 100** (1 800–2 350) |
| Lille ring | 1 750 | **1 850** (1 700–2 100) | **1 950** (1 750–2 200) |
| Brest | 1 800 | **2 100** (1 900–2 400) | **2 400** (2 050–2 650) |
| Brest métropole ring | 1 750 | **2 000** (1 850–2 300) | **2 250** (2 000–2 500) |
| Bourg-en-Bresse | 1 750 | **1 650** (1 500–1 900) | **2 050** (1 850–2 300) |
| Angoulême | 1 700 | **1 650** (1 500–1 850) | **1 750** (1 600–1 950) |
| Épernay | 1 750 | **1 650** (1 500–1 900) | **1 900** (1 750–2 100) |
| Marboz | 1 650 | **1 650** (1 500–1 900) | **2 050** (1 850–2 300) |
| Gimont | 1 600 | **1 600** (1 450–1 850) | **1 850** (1 700–2 050) |
| Équennes-Éramecourt | 1 600 | **1 750** (1 600–2 000) | **1 800** (1 650–2 000) |

- **Flats** were close: within 10 % of the earlier values, except Brest (+17 %) and its ring (+14 %).
- **Houses** were too cheap everywhere, by 3 % (Angoulême) to 33 % (Brest). A house costs more to rebuild per m² than a flat in all ten.
- Until now these ten used one cost for every home; Paris and Lyon already had a separate house cost.
- The ranges are slightly narrower than the earlier notes would give: they leave out the spread of the house survey, the uncertainty of the price index for flats, and basements.

## Effect on the results

Run of 23 December 2026: same model and same source data as before, only the costs changed. Central case; before → after. In the two rings, fifths are ranked within each commune.

| Territory | Land share of value, % | Typical house, % | Poorest fifth, % | Richest fifth, % |
|---|---|---|---|---|
| Lille | 63.5 → 62.4 | −7.6 → −8.6 | −2.7 → −3.2 | +6.7 → +7.6 |
| Lille and first ring | 61.7 → 60.1 | +11.7 → +10.9 | +2.6 → +2.2 | +8.9 → +9.4 |
| Brest | 52.1 → 44.9 | +23.2 → +21.6 | −11.5 → −15.8 | +16.4 → +21.4 |
| Brest métropole | 54.8 → 45.8 | −2.3 → −4.9 | −11.5 → −15.8 | +16.4 → +21.4 |
| Bourg-en-Bresse | 46.4 → 47.0 | +71.3 → +62.7 | +14.1 → +14.0 | +2.3 → +0.7 |
| Angoulême | 44.9 → 45.5 | +7.2 → +6.9 | −12.1 → −11.8 | +11.6 → +11.3 |
| Épernay | 48.2 → 49.6 | +43.4 → +41.5 | +12.1 → +11.6 | +25.9 → +21.9 |
| Marboz | 51.9 → 46.7 | +29.4 → +29.7 | — | — |
| Gimont | 62.7 → 60.5 | −35.8 → −35.9 | — | — |
| Équennes-Éramecourt | 63.6 → 59.7 | −17.0 → −17.5 | — | — |

- **The conclusions on income do not change**, in the central case or the local variant: the poorest fifth still does better than the richest in the same territories, and its tax still rises or falls in the same ones.
- **One count on the home page changes**: small buildings of 2 to 4 homes now pay less in 12 territories out of 22, not 11 (Épernay).
- **Brest moves most.** Land falls from 52 to 45 % of value, and the gap between the poorest and richest fifths widens.
- **Four figures change sign, all within one point of zero.** Central case: small buildings in Épernay (+0.5 → −0.3 %), the typical social-housing parcel in Lille (+0.5 → −0.7 %), and the total of the fourth income fifth in Lille and its ring (+0.3 → −0.1 %). Local variant: "other" buildings in Bourg-en-Bresse (+0.3 → −0.6 %).
- **Largest moves, vacant land aside:** 9.2 points for a category (typical house in Bourg-en-Bresse, local variant) and 7.7 points for an income group (typical household of Brest's richest fifth, local variant). Simple parcel medians of an income group move by up to 9.2 points.
- **Land falls to a low share in the Brest suburbs**: 25 % in Guilers, 26 % in Bohars, 30 % in Plouzané, 31 % in Plougastel-Daoulas and 35 % in Gouesnou (Capinghem, near Lille, is also at 35 %). The number of communes below the 40 % reference mark goes from 3 to 8 out of 221. In Guilers and Bohars, 20 % and 25 % of built parcels now reach the 15 % lower limit the model sets on land (1 % and 2 % before), so their land share is partly set by that limit; it is under 6 % in the three others. This suggests the costs may be on the high side for these suburbs, first of all the Finistère house cost (flat costs also rose, by 14 %). Tested below.

### Brest at the low end of the range

Flats 1 900 and houses 2 050 in Brest, 1 850 and 2 000 in the suburbs; run of 23 December 2026, not published. Central case.

| | Before | Adopted | Low end |
|---|---|---|---|
| Land share, Brest / métropole, % | 52.1 / 54.8 | 44.9 / 45.8 | 49.7 / 51.2 |
| Poorest / richest fifth, Brest, % | −11.5 / +16.4 | −15.8 / +21.4 | −12.7 / +17.3 |
| Typical house, Brest / métropole, % | +23.2 / −2.3 | +21.6 / −4.9 | +22.4 / −3.5 |
| Land share, Guilers / Bohars, % | 39.5 / 40.8 | 25.2 / 25.9 | 32.4 / 33.2 |
| Built parcels at the 15 % limit, Guilers / Bohars, % | 0.7 / 1.8 | 19.6 / 24.9 | 2.7 / 9.0 |

No income group (total or typical household) changes sign between the adopted and the low values, in the central case or the local variant. The size of the gap between fifths does depend on the cost. Four of the five suburbs stay below 40 % (Gouesnou rises to 40.9 %).

## Sources

Fetched and read on 23 December 2026.

**Flats: building cost of new social housing**, € excl. VAT per m² of *surface utile*, outside VEFA. DHUP, *Bilan des logements aidés* 2021 (table 8.1, printed p. 64, PDF p. 67) and 2022 (table 6.12).

| Region | 2021 | 2022 |
|---|---|---|
| Hauts-de-France | 1 732 | 1 638 |
| Bretagne | 1 926 | 1 777 |
| Auvergne-Rhône-Alpes | 1 642 | 1 571 |
| Nouvelle-Aquitaine | 1 530 | 1 602 |
| Grand Est | 1 624 | 1 552 |
| Occitanie | 1 667 | 1 425 |

**Houses: SDES survey EPTB**, mean cost ÷ mean floor area by département. The 2025 edition is now out and is used as a check.

| Département | 2024: cost, m² | €/m² | 2025: cost, m² | €/m² | Houses surveyed, 2024 and 2025 |
|---|---|---|---|---|---|
| Nord | 247 788, 134 | 1 849 | 243 324, 132 | 1 843 | 736 and 861 |
| Finistère | 229 405, 109 | 2 105 | 223 816, 107 | 2 092 | 1 831 and 2 031 |
| Ain | 254 449, 125 | 2 036 | 239 371, 125 | 1 915 | 693 and 757 |
| Charente | 182 681, 105 | 1 740 | 186 922, 104 | 1 797 | 219 and 357 |
| Marne | 248 354, 132 | 1 881 | 232 326, 131 | 1 773 | 248 and 364 |
| Gers | 209 697, 115 | 1 823 | 202 830, 112 | 1 811 | 200 and 249 |
| Somme | 215 440, 121 | 1 780 | 205 473, 120 | 1 712 | 227 and 364 |

Links:
- https://www.financement-logement-social.logement.gouv.fr/IMG/pdf/bilan_2021_des_logements_aides_cle7111c2.pdf
- https://www.financement-logement-social.logement.gouv.fr/IMG/pdf/bilan_2022_des_logements_aides_cle7819a4.pdf
- `https://dreal.statistiques.developpement-durable.gouv.fr/eptb/{2024,2025}/{region}/caracteristiques_maisons_contruites.html`

## What is judgement, not source

1. **City premium for flats: +10 %** in Lille and Brest, +5 % in their rings, none in towns and villages. Lyon has +20 %, argued from a bias in the Auvergne-Rhône-Alpes sample; no such evidence was found for Lille or Brest, hence the smaller premium.
2. **Tight-plot premium for houses: +10 %** in Lille and Brest, +5 % in their rings, none elsewhere. Lyon and its ring have the same.
3. **The bounds on both premiums** (0 to 10 points either side of the central premium), which drive much of the ranges.
4. **Steps taken over from the earlier notes**: −7 % for basement parking, gross-area ratios of 0.74 (flats) and 0.82 (houses), finishing works at +6 %, house fees at +5 % in cities and +3 % elsewhere, and social housing as a stand-in for private flats.

## Limits

- The regional figure stands for a town. Gimont is not Toulouse, and Épernay is not Strasbourg.
- Houses use the 2024 survey indexed to 2025, as for Paris and Lyon, so all territories stay comparable. The 2025 survey alone would lower Bourg-en-Bresse, Marboz and Épernay by about 7 %, and the others by up to 5 % (Angoulême: +2 %). Moving every territory to the 2025 edition should be one separate decision.
- Grenoble, Annemasse, Sète, La Rochelle, Roubaix, Cahors and Figeac still have pilot values, not sourced in this way.
- No Gemini cross-check: its credits were exhausted on 23 December 2026.

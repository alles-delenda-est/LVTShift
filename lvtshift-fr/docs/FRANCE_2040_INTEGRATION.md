# LVTShift-FR × France 2040 — incremental LVT as a funding source

*Design note, 2026-12-17. Status: agreed in principle by Patrick (France 2040 `/grill-me` Round 2); not yet implemented. Companion documents live in the `weekend-review` repo under `france-2040/`.*

## 1. Context

The France 2040 simulator (`france-2040-sim`, a 2026–2056 household panel plus macro model) uses LVTShift-FR in two modes:

| Mode | What it is | Where it is modelled today |
|---|---|---|
| **(a) Equal-yield replacement** (`lvt_mode = remplacement`) | The repo's scenarios at constant total yield: **S1** replaces TFPB, THRS and DMTO; **S2** also removes the property capital-gains tax (with an optional IFI toggle); **S3** also removes taxes on rents | This repo (`run_pipeline.py`, upstream solver) |
| **(b) Incremental** (`lvt_mode = incremental`) | Mode (a) **plus** an extra rate on land value (`lvt_increment`). Its net yield funds cuts to other taxes (payroll, IR, etc.) chosen in France 2040's `financement` selector | **New**, specified here |

Mode (b) is a tax *increase* on land. That changes several things that mode (a)'s equal-yield framing lets us gloss over. The points below must be handled before mode (b) numbers are published.

## 2. Points the model must handle

### 2.1 Capitalisation (the dominant effect)

- **House view** (`research/dynamic-effects.md` §1.2 point 2 and §5.4): recurrent land taxes capitalise into land prices at about **100%**, with a **60%** sensitivity case.
- **In mode (a)**, capitalisation roughly nets out across owners. It does so *only if* the removed taxes (TFPB on buildings, DMTO, and for S2/S3 the capital-gains tax and taxes on rents) capitalise as fully as the LVT. That condition is not yet quantified for S2/S3 (§5.4).
- **In mode (b), the increment does not net out.** It is a loss of land wealth for owners at announcement, equal to the present value of the extra charge. With land value V = R / (r − g + τ), where R is land rent, r the discount rate, g land-rent growth and τ the recurrent land-tax rate:
  - **exact:** ΔV / V₀ = −τ_inc / (r − g + τ₀ + τ_inc), where τ₀ is the rate before the increment;
  - **first-order approximation:** ΔV ≈ −τ_inc · V₀ / (r − g + τ₀). It overstates the loss for large increments, so don't use it in the model.
  - **Worked example:** r − g = 3%, τ₀ = 0.5%, τ_inc = 0.2% → land values fall by 0.2 / 3.7 ≈ **5.4%**.
  - r and g must be explicit parameters and shown as a sensitivity. At 100% capitalisation the formula applies as is; the 60% case scales ΔV by 0.6.
- **Who bears it:** current owners, at announcement. Future buyers pay a lower price, and their price-plus-tax total is roughly unchanged.

### 2.2 Base and headroom

- **Base:** households' land under buildings (*terrains bâtis*, Insee balance-sheet accounts, end 2024) is ≈ **€4.0–4.2 tn**. The whole economy (households, firms and general government) holds ≈ €6.7 tn. *The end-2025 vintage revises 2024; always state the vintage.*
- **Rule of thumb:** each extra 0.1% on households' built land ≈ **€4 bn/yr**; on the whole-economy base ≈ €6.7 bn/yr. Both are before capitalisation and behaviour. The base definition, including whether firms' and public land is in or out, must be stated with every figure.
- **Express the cap in land-value terms.** Cap and display `lvt_increment` as a rate on land value (‰), and as the **share of land rent absorbed**: total τ / r_land, where r_land = R / V₀ = r − g + τ₀. In the worked example r_land = 3.5%, so a total τ of 0.7% absorbs **20%** of land rent. This tells the user how close the policy is to taxing away the whole rent.
- **Reconcile current yields first.** The sources disagree: TFPB €42–54 bn depending on scope (DGFiP vs DGCL), DMTO €10–13 bn, THRS €2.4–3.2 bn.

### 2.3 Who receives the revenue: Art. 72-2 and own resources

- **Current recipients:** TFPB goes to the communes (since the 2021 reform), DMTO mainly to the départements, THRS to the communes. The cuts that mode (b) funds are national.
- **The constraint is the own-resources ratio, not a ban on national taxes.** Art. 72-2 al. 3 and organic law n° 2004-758 require own resources to remain a *part déterminante* of each category's total resources, measured against the 2003 reference ratio.
  - Shares of national taxes count as own resources.
  - Dotations (DGF) do not.
- **This applies to mode (a) as much as to mode (b).** Any replacement of local TFPB/THRS/DMTO yield raises it.
- **Options:**
  1. a local LVT keeps the ratio intact;
  2. a national levy with a share assigned to each category of local authority. This is the route accepted for the 2021 removal of the taxe d'habitation and the CVAE (the VAT share).
  
  Compensation through the DGF alone would *lower* the ratio and is the riskiest option.
- `LVT_LEGAL_DECISIONING_GUIDE.md` should get a section on this choice.

### 2.4 Liquidity: asset-rich, cash-poor owners

- Mode (b) raises the annual bill without raising cash income. Retired owner-occupiers in high land-value areas are the obvious losers.
- **Option to model:** deferral, i.e. a lien on the property recovered at sale or inheritance, with interest at the State's borrowing rate.
- **Division of labour:**
  - LVTShift-FR supplies **bill distributions** by property category × IRIS income quintile × land-price stratum.
  - The France 2040 panel, using its own household data (Filosofi/ENL-calibrated age, decile and tenure), applies those distributions to compute the share of owner-occupier households whose incremental bill exceeds X% of disposable income.
  - LVTShift-FR has no household-level age, income or tenure, and must not imply it (aggregate-only rule).
- Presentation follows the site spec §8: lead with the share who pay more, and never headline only the most favourable cases.

### 2.5 Pairing with DMTO

When mode (a) already abolishes DMTO, France 2040's standalone DMTO lever (#19) is disabled. When LVT is off, #19 can run on its own. Mode (b) never re-introduces DMTO.

### 2.6 Efficiency: no double counting

- The growth effect of swapping a labour tax for a land tax is counted **once**, through the channel of the *funded* cut (e.g. the employment elasticity of an employer-contribution cut). There is no separate "LVT growth bonus".
- That funded-cut channel carries the same caveat as `dynamic-effects.md` §1.2 point 5. The cross-country "tax-and-growth" evidence is weakly identified, so mode (b) growth figures must be shown as a range with this caveat.

### 2.7 Rent effects

- **The LVT itself:** pass-through to rents is π = 0 by construction (`apl-rent-incidence.md` §5).
- **Removed taxes on landlords (S3):** use the repo's schedule (`apl-rent-incidence.md` §5):
  - 0.10 at 1–3 years (range 0–0.2);
  - 0.3 at 5 years (range 0.1–0.5);
  - 0.5 at 10+ years (range 0.25–0.75);
  - optional zonal split: tight zones (A bis/A) 0.35, other zones 0.6.
- **New point: tax cuts funded by mode (b) are partly absorbed by rents.**
  - Private tenants' extra income raises housing demand. Where supply is inelastic, part of it ends up as higher rents, and therefore as higher land values (see §3).
  - Consequence for this repo: the absorbed part is capitalised into land values, which **widens the LVT base**. Mode (b) therefore partly recaptures the rent absorption it causes. The two modules should exchange the induced Δ land value by land-price stratum, so this feedback is computed rather than assumed.

## 3. Rent absorption of tax cuts (parameter shared with France 2040)

The share of a **private-sector tenant** household's net-income gain absorbed by rent increases is:

  `absorption(t, zone) = s_H · η_Y · π_sub(t, zone)`

- `s_H`: private tenants' **rent-only** budget share of **disposable** income: **0.27** in tight zones (range 0.22–0.34), **0.22** elsewhere (0.18–0.25).
  - Source: converted from Insee Première n°2128 (Sept 2026, ENL 2023-24), where private tenants' net *taux d'effort* is 25.4%. That figure includes charges and energy and uses pre-tax income, so it must not be plugged in directly; nor should the 29.6% SRCV median.
  - The tight-zone value is low-medium confidence: no published aggregate by zone.
- `η_Y`: income elasticity of rent expenditure. **0.6** once households have adjusted (range 0.4–0.9; Albouy, Ehrlich & Liu 2016: "near 2/3" for US renters; no French renter estimate found). **0.25** in years 1–3 (range 0.1–0.4; judgement), because households adjust housing slowly.
- `π_sub`: pass-through to rents of a demand-side gain, from this repo's APL-type schedule (`apl-rent-incidence.md` §5): 0.6 in the short run, 0.45 at 3–8 years, 0.3 in the long run.
  - *Transfer caveat:* those values were estimated for housing allowances, which act on the small-unit, low-rent segment. Applying them to a general income gain is an assumption.

**Indicative values [I]** (central components; brackets vary s_H and η_Y over their ranges at the central π):

| Horizon (η_Y, π_sub) | Tight zones (A bis/A) | Other zones |
|---|---|---|
| Years 1–3 (0.25, 0.6) | ≈ 4% (1–8%) | ≈ 3% (1–6%) |
| 3–8 years (0.6, 0.45) | ≈ 7% (4–14%) | ≈ 6% (3–10%) |
| Long run (0.6, 0.3) | ≈ 5% (3–9%) | ≈ 4% (2–7%) |

- **Shape:** absorption rises then falls. Demand adjusts slowly at first, and supply catches up later.
- **Cross-check:** US minimum-wage studies find landlords capture ≈ 10 cents per dollar of wage gain (Borg et al., arXiv 2208.01791), consistent with the 3–8 year values. Fack's 78% for APL is a rent-linked subsidy and an upper bound, not a comparator.
- Validate before publication; the full sources are in `weekend-review/france-2040/research/05_housing_share_elasticity.md`.

- **The average effect is lower than the table.** Sitting tenants are protected by the IRL cap and the re-letting rule (`apl-rent-incidence.md` §4.2 point 5), so absorption builds up mainly through new lets. **Social-housing tenants** (regulated rents) get **no** absorption.
- **Targeted housing aid (APL):** use π_sub directly, not this formula.
- **Owners:** no rent absorption, but the same demand pressure shows up as land-value gains (§2.1, §2.7).

## 4. Interface: what France 2040 needs from LVTShift-FR

All outputs are **aggregates** by property category × IRIS income quintile × land-price stratum, consistent with the repo's aggregate-only rule:
1. land value and taxable base under each scenario;
2. the current tax baseline (TFPB, THRS, DMTO), using both of the repo's baselines;
3. the incremental yield per ‰ of `lvt_increment`;
4. the capitalisation loss (§2.1) and the distribution of incremental bills (§2.4). Household-level breakdowns (age, decile, tenure) are computed in France 2040, not here;
5. the elasticity of land value to local rent / demand shocks (for the §2.7 feedback).

## 5. Open questions

- Discount rate and land-value growth for the capitalisation present value (§2.1).
- Does replacing local resources with a national levy keep each category's own-resources ratio above the 2003 reference (§2.3)? And is a per-category tax-share mechanism needed, as for TH/CVAE?
- Calibrating `s_H` and `η_Y` from open data, and validating the transfer of APL-type π_sub to general income gains (§3).
- Whether the taxes removed in S2/S3 capitalise as fully as the LVT, the condition for mode (a) netting out (§2.1).
- How to scale up from LVTShift-FR's commune sample to the national land-price strata used by the France 2040 panel.

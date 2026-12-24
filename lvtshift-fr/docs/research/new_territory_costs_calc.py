"""
Arithmetic behind new-territory-costs-2026-12.md: construction costs for the
ten territories added on 1 December 2026, with the method already used for
Paris and Lyon (construction-costs-2025.md, house-costs-2025.md).

Flats: SISAL "bâtiment" cost, EUR excl. VAT per m² of surface utile, new
ordinary social housing outside VEFA (Bilan 2021 table 8.1, Bilan 2022 table
6.12), each year indexed to 2025 with BT01, then averaged.
Houses: SDES EPTB, mean cost / mean area by département, 2024 (indexed) and
2025 (as published).
Results: 2025 EUR, VAT and fees included, per m² of true gross floor area.

Run:  python new_territory_costs_calc.py
"""

from math import sqrt

BT01 = {2021: 1.132, 2022: 1.058, 2024: 1.014}      # to 2025
# (central, low, high), as in construction-costs-2025.md §4
PARKING = (0.93, 0.88, 1.00)
SU_TO_GROSS = (0.74, 0.70, 0.79)
FEES = (1.15, 1.12, 1.18)
VAT = 1.20
# as in house_costs_calc.py
FINISH = (1.06, 1.03, 1.10)
HAB_PER_SDP = (0.90, 0.97, 0.86)
HOUSE_INDEX = (1.014, 0.961, 1.030)
COST_NET_TO_GROSS_HOUSE = 0.82

# région: SISAL bâtiment 2021, 2022
SISAL = {
    "Hauts-de-France": (1732, 1638), "Bretagne": (1926, 1777),
    "Auvergne-Rhône-Alpes": (1642, 1571), "Nouvelle-Aquitaine": (1530, 1602),
    "Grand Est": (1624, 1552), "Occitanie": (1667, 1425),
}
# département: EPTB (mean cost, mean m² SDP) in 2024 and in 2025
EPTB = {
    "Nord": ((247_788, 134), (243_324, 132)), "Finistère": ((229_405, 109), (223_816, 107)),
    "Ain": ((254_449, 125), (239_371, 125)), "Charente": ((182_681, 105), (186_922, 104)),
    "Marne": ((248_354, 132), (232_326, 131)), "Gers": ((209_697, 115), (202_830, 112)),
    "Somme": ((215_440, 121), (205_473, 120)),
}
# Local premium over the regional mean and tight-plot premium: judgement, as
# for Lyon (1.20 and 1.10); none for towns and villages.
CITY = ((1.10, 1.00, 1.20), (1.05, 1.00, 1.10), (1.10, 1.00, 1.20))
RING = ((1.05, 1.00, 1.15), (1.03, 1.00, 1.06), (1.05, 1.00, 1.15))
TOWN = ((1.00, 0.95, 1.10), (1.03, 1.00, 1.06), (1.00, 1.00, 1.10))

# territory: région, département, premia (flats, house fees, house plot), value in use
AREAS = {
    "Lille": ("Hauts-de-France", "Nord", CITY, 1850),
    "Lille ring": ("Hauts-de-France", "Nord", RING, 1750),
    "Brest": ("Bretagne", "Finistère", CITY, 1800),
    "Brest métropole ring": ("Bretagne", "Finistère", RING, 1750),
    "Bourg-en-Bresse": ("Auvergne-Rhône-Alpes", "Ain", TOWN, 1750),
    "Angoulême": ("Nouvelle-Aquitaine", "Charente", TOWN, 1700),
    "Épernay": ("Grand Est", "Marne", TOWN, 1750),
    "Marboz": ("Auvergne-Rhône-Alpes", "Ain", TOWN, 1650),
    "Gimont": ("Occitanie", "Gers", TOWN, 1600),
    "Équennes-Éramecourt": ("Hauts-de-France", "Somme", TOWN, 1600),
}


def plausible(central: float, low: float, high: float) -> tuple:
    """Geometric midpoint between the central value and each outer bound."""
    return central, sqrt(central * low), sqrt(central * high)


def flats(region: str, premium: tuple) -> tuple:
    y21, y22 = SISAL[region]
    base = (y21 * BT01[2021] + y22 * BT01[2022]) / 2
    return plausible(*(base * premium[i] * PARKING[i] * SU_TO_GROSS[i] * FEES[i] * VAT
                       for i in range(3)))


def houses(dept: str, fees: tuple, plot: tuple) -> tuple:
    cost, area = EPTB[dept][0]
    return plausible(*(cost / area * HOUSE_INDEX[i] * FINISH[i] * fees[i] * plot[i]
                       / HAB_PER_SDP[i] * COST_NET_TO_GROSS_HOUSE for i in range(3)))


def houses_2025(dept: str, fees: tuple, plot: tuple) -> float:
    cost, area = EPTB[dept][1]
    return cost / area * FINISH[0] * fees[0] * plot[0] / HAB_PER_SDP[0] * COST_NET_TO_GROSS_HOUSE


if __name__ == "__main__":
    print(f"{'':22s}{'in use':>7s}  {'flats (range)':20s} {'houses (range)':20s} houses, EPTB 2025")
    for name, (region, dept, (prem, fees, plot), now) in AREAS.items():
        f, h = flats(region, prem), houses(dept, fees, plot)
        print(f"{name:22s}{now:7d}  {f[0]:5.0f} ({f[1]:.0f}-{f[2]:.0f})   "
              f"{h[0]:5.0f} ({h[1]:.0f}-{h[2]:.0f})   {houses_2025(dept, fees, plot):5.0f}")

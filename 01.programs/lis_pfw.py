"""LIS rounds in the Price Framework (PFW), shared by the pipeline scripts.

The PFW lists the survey rounds currently in datalibweb (DLW), so its LIS rows
are both the rounds to request from LIS and the rounds of the DLW baseline.
"""

from dlwvol import Datalib


PROFILE = "SURVEY_VOLUME"

# Intentionally limited to the existing countries, so that adding one is a
# deliberate action: a LIS country missing here stops the scripts.
ISO2 = {
    "AUS": "AU", "AUT": "AT", "BEL": "BE", "CAN": "CA", "CHE": "CH",
    "CZE": "CZ", "DEU": "DE", "DNK": "DK", "ESP": "ES", "FIN": "FI",
    "FRA": "FR", "GBR": "GB", "GRC": "GR", "HUN": "HU", "IRL": "IE",
    "ISR": "IL", "ITA": "IT", "JPN": "JP", "KOR": "KR", "LUX": "LU",
    "NLD": "NL", "NOR": "NO", "POL": "PL", "ROU": "RO", "SVK": "SK",
    "SVN": "SI", "SWE": "SE", "TWN": "TW", "USA": "US",
}


def datalib():
    return Datalib(profile=PROFILE)


def load_pfw(dl=None):
    dl = dl or datalib()
    pfw = dl.load("GMD", "Support", 2005, survey="CPI", kind="raw",
                  filename="Survey_price_framework.dta")
    return pfw[["code", "year", "survname"]].copy()


def lis_rounds(pfw):
    """One row per LIS round in the PFW, flagging the latest round of the
    countries that still use LIS (their latest PFW round is LIS)."""
    pfw = pfw.copy()
    pfw["year"] = pfw["year"].astype(int)
    pfw["survname"] = pfw["survname"].fillna("").str.upper()

    # a survey is LIS if any "-"-separated part of its name is exactly "LIS"
    pfw["is_lis"] = pfw["survname"].str.split("-").apply(lambda parts: "LIS" in parts)

    pfw["latest_year"] = pfw.groupby("code")["year"].transform("max")
    pfw["latest_lis_year"] = (pfw["year"] * pfw["is_lis"]).groupby(pfw["code"]).transform("max")

    lis = pfw.loc[pfw["is_lis"], ["code", "survname", "latest_year", "latest_lis_year", "year"]].copy()

    # the country still uses LIS: its latest PFW round is LIS, and this row is that round
    lis["current_lis"] = ((lis["latest_lis_year"] == lis["latest_year"])
                          & (lis["latest_year"] == lis["year"]))

    check_codes(lis)
    return lis.sort_values(["code", "year"], kind="stable").reset_index(drop=True)


def requested_rounds(pfw, current_year):
    """The rounds to request from LIS: every LIS round in the PFW, plus every
    year after the latest round of the countries still using LIS, up to
    current_year (to pick up new rounds)."""
    lis = lis_rounds(pfw)
    lis["year"] = [list(range(y, current_year + 1)) if cur else [y]
                   for y, cur in zip(lis["year"], lis["current_lis"])]
    lis = lis.explode("year").astype({"year": int})
    return lis.reset_index(drop=True)


def check_codes(lis):
    """Equivalent of the do-file's merge ..., assert(match)."""
    in_data = set(lis["code"])
    unmapped = sorted(in_data - ISO2.keys())
    unused = sorted(ISO2.keys() - in_data)
    if unmapped:
        raise ValueError(f"LIS countries in the PFW without an ISO2 code in ISO2: {unmapped}")
    if unused:
        raise ValueError(f"Countries in ISO2 with no LIS survey in the PFW: {unused}")

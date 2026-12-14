"""One-off: extract the (country, survey_name) -> survey_acronym mapping from
the legacy LIS datasets.xlsx (sheet LIS_survname) into a diff-friendly csv.

Survey names in the xlsx were edited by hand and carry a " (Country)" suffix, so
they are normalised to the spelling used by the LIS source (survey_list.csv).
"""
import pandas as pd

XLSX = "02.data/_aux/LIS datasets.xlsx"
SURVEY_LIST = "02.data/_aux/survey_list.csv"
OUT = "02.data/_aux/survey_acronyms.csv"

COUNTRY_ALIASES = {"Czech Republic": "Czechia"}

# (country, xlsx spelling) -> LIS source spelling, for names that differ
# beyond the country suffix
RENAMES = {
    ("China", "Chinese Household Income Survey (CHIP)"):
        "Chinese Household Income Project (CHIP) Survey",
    ("Colombia", "Great Integrated Household Survey (GEIH)"):
        "Great Integrated Household Survey (GEIH-M05)",
    ("Belgium", "Panel Study on Belgian Households (PSBH) and European Community Household Panel (ECHP)"):
        "Panel Study on Belgian Households (PSBH) / European Community Household Panel (ECHP)",
    ("Czechia", "Survey on Income and Living Conditions (SILC)"):
        "Statistics on Income and Living Conditions survey (EU-SILC)",
    ("Iceland", "Survey on Income and Living Conditions (SILC)"):
        "EU Statistics on Income and Living Conditions (EU-SILC) Iceland (plus national variables)",
    ("Germany", "Income and Consumer Survey (ICS)"):
        "Income and Consumer Survey (EVS)",
    ("Ireland", "Survey of Income Distribution, Poverty and Usage of State Services"):
        "Survey of Income Distribution Poverty and Usage of State Services",
    ("Ireland", "Living in Ireland Survey and European Community Household Panel (ECHP)"):
        "Living in Ireland Survey / European Community Household Panel (ECHP)",
    ("Luxembourg", 'Socio-economic Panel "Living in Luxembourg" (PSELL I)'):
        "Socio-economic Panel Living in Luxembourg (PSELL I)",
    ("Luxembourg", 'Socio-economic Panel "Living in Luxembourg" (PSELL II) / European Community Household Panel (ECHP)'):
        "Socio-economic Panel Living in Luxembourg (PSELL II) / European Community Household Panel (ECHP)",
    ("Luxembourg", 'Socio-economic Panel "Living in Luxembourg" (PSELL III) / Survey on Income and Living Conditions (SILC)'):
        "Socio-economic Panel Living in Luxembourg (PSELL III) / Survey on Income and Living Conditions (SILC)",
    ("Norway", "Income Distibution Survey"): "Income Distribution Survey",
    ("Panama", "Continous Household Survey (ECH)"):
        "Continuous Household Survey (ECH)",
    ("Paraguay", "Continous Household Survey (EPH)"):
        "Permanent Household Survey (EPH)",
    ("Romania", "Integrated Household Survey"): "Integrated Household Survey (IHS)",
    ("Spain", "Household Budget Continuous Survey (HBS)"):
        "Household Budget Continuous Survey (HBCS)",
}

old = pd.read_excel(XLSX, sheet_name="LIS_survname")
name = (old["surveyname"].str.replace("\xa0", " ", regex=False)
        .str.replace(r"\s+", " ", regex=True).str.strip())
parts = name.str.extract(r"^(.*) \(([^()]*)\)$")
old["name_clean"] = parts[0].fillna(name)
old["country"] = parts[1].replace(COUNTRY_ALIASES)

lst = pd.read_csv(SURVEY_LIST)
valid = set(lst["country"])

# names with no country suffix (or a non-country suffix like "(ECHP)"):
# take the country from other rows sharing the same country_code
code_to_country = (old[old["country"].isin(valid)].groupby("country_code")["country"]
                   .agg(lambda s: s.value_counts().index[0]))
bad = ~old["country"].isin(valid)
old.loc[bad, "name_clean"] = name[bad]
old.loc[bad, "country"] = old.loc[bad, "country_code"].map(code_to_country)

old["survey_name"] = [RENAMES.get((c, n), n)
                      for c, n in zip(old["country"], old["name_clean"])]
old["survey_acronym"] = old["survey_acronym"].str.strip()

cols = ["country_code", "country", "survey_name", "survey_acronym"]
mapping = old[cols].drop_duplicates()
conflicts = mapping[mapping.duplicated(["country", "survey_name"], keep=False)]
if not conflicts.empty:
    print("WARNING: conflicting acronyms:")
    print(conflicts.sort_values(["country", "survey_name"]).to_string(index=False))

mapping = mapping.sort_values(["country", "survey_name", "survey_acronym"])
mapping.to_csv(OUT, index=False, encoding="utf-8")
print(f"Wrote {len(mapping)} rows to {OUT}")

import pandas as pd
import requests


LIS_METIS_URL = "https://devwww.lisdatacenter.org/frontend"
SURVEY_LIST = "02.data/_aux/survey_list.csv"
ACRONYMS = "02.data/_aux/survey_acronyms.csv"
MISSING_ACRONYMS = "02.data/_aux/survey_acronyms_missing.csv"


def read_survey_extra_info(id):
    data = requests.get(f"{LIS_METIS_URL}/dataset/{id}").json()

    return {
        "label": data["dataOriginal"]["survey"]["labelEnglish"],
        "hholds": data["size"]["hid"]["value"],
    }


def read_main_list():
    data = requests.get(f"{LIS_METIS_URL}/databasesWithDatasets").json()

    lis = next((dst["countries"] for dst in data if dst["name"] == "LIS"), [])

    rows = []
    for country in lis:
        for key, surveys in country.items():
            if key == "name":
                continue
            wave = key
            for survey in surveys:
                rows.append({
                    "id": survey["id"],
                    "country": country["name"],
                    "wave": wave,
                    "currency": survey["currency"]["codeIso"],
                    "survey": survey["name"],
                    "label": survey["label"],
                    "survey_name": "",
                    "year": survey["year"],
                    "hholds": None,
                })
    return rows


def check_acronyms(surveys):
    acronyms = pd.read_csv(ACRONYMS)
    unique = (surveys[["country", "survey_name"]]
              .drop_duplicates()
              .sort_values(["country", "survey_name"]))
    merged = unique.merge(acronyms, on=["country", "survey_name"], how="left")

    missing = merged[merged["survey_acronym"].isna()]
    unused = acronyms.merge(unique, on=["country", "survey_name"],
                            how="left", indicator=True).query("_merge == 'left_only'")

    if missing.empty:
        print("All surveys have acronyms")
    else:
        print(f"{len(missing)} survey names need an acronym:")
        print(missing[["country", "survey_name"]].to_string(index=False))
        codes = acronyms.drop_duplicates("country").set_index("country")["country_code"]
        missing[["country", "survey_name"]].assign(
            country_code=lambda d: d["country"].map(codes),
            survey_acronym="")[["country_code", "country", "survey_name",
                                "survey_acronym"]].to_csv(
            MISSING_ACRONYMS, index=False, encoding="utf-8")

    if not unused.empty:
        print(f"\n{len(unused)} acronym entries not found in {SURVEY_LIST}:")
        print(unused[["country", "survey_name", "survey_acronym"]]
              .to_string(index=False))


df_incoming = pd.DataFrame(read_main_list())
df_previous = pd.read_csv(SURVEY_LIST)

new_rows = df_incoming[~df_incoming["id"].isin(df_previous["id"])].copy()

for idx, row in new_rows.iterrows():
    extra_info = read_survey_extra_info(row["id"])
    new_rows.at[idx, "survey_name"] = extra_info["label"]
    new_rows.at[idx, "hholds"] = extra_info["hholds"]

if new_rows.empty:
    print("No new surveys")
    df_full = df_previous
else:
    print(f"Added {len(new_rows)} new surveys")
    df_full = (pd.concat([df_previous, new_rows], ignore_index=True)
               .sort_values(["country", "year"], kind="stable"))
    df_full.to_csv(SURVEY_LIST, index=False,
                   columns=df_incoming.columns, encoding="utf-8")

check_acronyms(df_full)

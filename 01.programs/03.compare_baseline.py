"""Compare the LIS download with the DLW baseline: which rounds are new or revised.

Replaces 02.LIS_organize_output.do, 03.LIS_compare_dlw.do and 04.Append_new_LIS_bases.do.

1. Load the LIS download (the long CSV written by 01.LIS_1000bins.R) and keep
   the rounds 00.prepare_surveylist.py requests (lis_pfw.requested_rounds):
   the download may hold more, e.g. the EU-SILC-era rounds we don't use.
2. Put it on the DLW basis, as 02.LIS_organize_output.do did:
     * euro rounds back to the pre-euro national currency: welfare / cur_adj
       (CPI file, datalevel 2)
     * ISR before 1992: welfare * 1000
3. Attach the survey acronym: the PFW one for rounds in the PFW; for the later
   years of the countries still using LIS, the one from _aux/survey_list.csv +
   _aux/survey_acronyms.csv, else that of the country's latest PFW round.
4. Compare it bin by bin with the latest baseline (02.build_baseline.py), within
   a relative tolerance: DLW stores weight as float32, so exact equality never holds.

Each round gets a status:
  new              in the download, not in DLW                      -> upload
  revised          in both, and some bin differs beyond the tolerance -> upload
  unchanged        in both, all bins within the tolerance
  needs_pfw        new round with no PFW entry: add it to the PFW, then to the
                   CPI file, then rerun this script
  needs_cpi        new or revised round in the PFW but not in the CPI file
                   (datalevel 2, same survname): add it, then rerun
  not_in_download  in DLW, but LIS returned nothing for it (check: withdrawn?)
  not_requested    in the download, but not a round we use: ignored
Only new and revised rounds go to the upload file.

Outputs (paths relative to the repo root):
  02.data/comparison/LIS_comparison_<YYYYMMDD>.csv
      one row per round: status, notes, and for revised rounds the size of
      the change (largest relative bin difference, mean and Gini ratios)
  02.data/comparison/LIS_upload_<YYYYMMDD>.dta
      bins of the new and revised rounds, on the DLW basis, for the upload
      (05.upload_to_primus.do) and for sharing:
      code year survname status bins welfare weight share min max

Usage:
  python 01.programs/03.compare_baseline.py [--input CSV] [--baseline DTA]
  (default: the newest wb_1000bin_append_<MonYYYY>.csv and LIS_baseline_<YYYYMMDD>.dta)
"""

import argparse
import glob
import os
import re
import sys
from datetime import date, datetime

import numpy as np
import pandas as pd

from lis_pfw import datalib, load_pfw, requested_rounds


INPUT_DIR = "02.data"
WORK_DIR = "02.data/work"
SURVEY_LIST = "02.data/_aux/survey_list.csv"
ACRONYMS = "02.data/_aux/survey_acronyms.csv"
COMPARISON_OUT = f"{WORK_DIR}/LIS_comparison_{date.today():%Y%m%d}.csv"
UPLOAD_OUT = f"{WORK_DIR}/LIS_upload_{date.today():%Y%m%d}.dta"

# bins are "the same" within this relative difference; DLW keeps weight as
# float32 (~1e-7) and the download agrees with DLW to ~1e-7 otherwise
RTOL = 1e-6
ATOL = 1e-6  # for bins at (or next to) zero welfare

KEY = ["code", "year"]


# ------------------------------------------------------------------ inputs
def newest(pattern, regex, parse):
    """Newest file matching pattern, by the date in its name."""
    dated = [(parse(m.group(1)), f) for f in glob.glob(pattern)
             if (m := re.search(regex, os.path.basename(f)))]
    if not dated:
        raise FileNotFoundError(f"no file matching {pattern}")
    return max(dated)[1]


def default_input():
    return newest(f"{INPUT_DIR}/wb_1000bin_append_*.csv",
                  r"^wb_1000bin_append_([A-Z][a-z]{2}\d{4})\.csv$",
                  lambda s: datetime.strptime(s, "%b%Y"))


def default_baseline():
    return newest(f"{WORK_DIR}/LIS_baseline_*.dta",
                  r"^LIS_baseline_(\d{8})\.dta$",
                  lambda s: datetime.strptime(s, "%Y%m%d"))


def load_download(path):
    lis = pd.read_csv(path, usecols=["bin", "avg_welfare", "pop", "min", "max",
                                     "country_code", "surveyid_year", "currency"])
    lis = lis.rename(columns={"country_code": "code", "surveyid_year": "year",
                              "avg_welfare": "welfare", "pop": "weight", "bin": "bins"})
    lis["currency"] = lis["currency"].str.strip()
    return lis


def lis_acronyms():
    """Survey acronym of every LIS dataset, by country code and year."""
    sl = pd.read_csv(SURVEY_LIST, encoding="utf-8")
    acr = pd.read_csv(ACRONYMS, encoding="utf-8")
    out = sl.merge(acr, on=["country", "survey_name"], how="left")
    out = out.rename(columns={"country_code": "code", "survey_acronym": "survname_lis"})
    return out[["code", "year", "survname_lis"]].dropna(subset=["code"]).drop_duplicates(KEY)


def load_cur_adj(dl):
    cpi = dl.load("GMD", "Support", 2005, survey="CPI", kind="raw",
                  filename="Final_CPI_PPP_to_be_used.dta")
    cpi = cpi[cpi["datalevel"] == 2]
    return cpi[["code", "year", "survname", "cur_adj"]].astype({"year": int})


# ------------------------------------------------------------------ steps
def attach_survname(rounds, requested):
    """PFW acronym for rounds in the PFW; for the later years, the LIS survey
    list one, else the one of the country's latest PFW round."""
    rounds = (rounds.merge(requested[KEY + ["survname", "in_pfw"]], on=KEY, how="left")
              .merge(lis_acronyms(), on=KEY, how="left"))
    pfw_name, lis_name = rounds["survname"], rounds["survname_lis"]
    rounds["survname"] = pfw_name.where(rounds["in_pfw"], lis_name.fillna(pfw_name))
    rounds["notes"] = ""
    other = pfw_name.notna() & lis_name.notna() & (pfw_name != lis_name)
    rounds.loc[other, "notes"] += ("PFW acronym " + pfw_name + ", LIS survey list " + lis_name + "; ")
    rounds.loc[lis_name.isna() & ~rounds["in_pfw"], "notes"] += "no acronym in _aux/survey_list.csv + survey_acronyms.csv (rerun get_survey_list.py); "
    return rounds.drop(columns="survname_lis")


def to_dlw_basis(lis, rounds, cur_adj):
    """Apply the euro and ISR adjustments of 02.LIS_organize_output.do, and flag
    the rounds without a CPI entry (a euro round without one is left unadjusted)."""
    rounds = rounds.merge(cur_adj, on=KEY + ["survname"], how="left", indicator="cpi")
    euro = rounds["currency"].str.contains("euro", case=False)
    rounds["has_cpi"] = (rounds.pop("cpi") == "both") & ~(euro & rounds["cur_adj"].isna())
    rounds["factor"] = 1.0
    rounds.loc[euro, "factor"] = 1 / rounds.loc[euro, "cur_adj"].fillna(1)
    rounds.loc[(rounds["code"] == "ISR") & (rounds["year"] < 1992), "factor"] = 1000.0

    lis = lis.merge(rounds[KEY + ["factor"]], on=KEY, how="left")
    for col in ["welfare", "min", "max"]:
        lis[col] = lis[col] * lis["factor"]
    return lis.drop(columns="factor"), rounds.drop(columns=["cur_adj", "factor"])


def gini(welfare, weight):
    order = np.argsort(welfare, kind="stable")
    y, w = welfare[order], weight[order]
    p = w / w.sum()
    total = (y * w).sum()
    if total <= 0:
        return np.nan
    lorenz = np.cumsum(y * w) / total
    return 1 - np.sum(p * (lorenz + np.concatenate([[0], lorenz[:-1]])))


def compare_round(new, old):
    """Status and size of the change for one round present on both sides."""
    if len(new) != len(old) or not np.array_equal(new["bins"].values, old["bin"].values):
        return {"status": "revised", "notes": f"bins: {len(old)} in DLW, {len(new)} in LIS; "}

    def rel(a, b):
        return np.max(np.abs(a - b) / np.maximum(np.abs(b), ATOL))

    nw, ow = new["welfare"].values, old["welfare"].values
    nt, ot = new["weight"].values, old["weight"].values
    same = (np.allclose(nw, ow, rtol=RTOL, atol=ATOL)
            and np.allclose(nt, ot, rtol=RTOL, atol=ATOL))
    mean_welfare_old = np.average(ow, weights=ot)
    mean_welfare_new = np.average(nw, weights=nt)
    gini_old = gini(ow, ot)
    gini_new = gini(nw, nt)
    return {
        "status": "unchanged" if same else "revised",
        "mean_welfare_old": mean_welfare_old,
        "mean_welfare_new": mean_welfare_new,
        "mean_ratio": mean_welfare_new / mean_welfare_old,
        "max_rel_diff_welfare": rel(nw, ow),
        "max_rel_diff_weight": rel(nt, ot),
        "gini_old": gini_old,
        "gini_new": gini_new,
        "gini_ratio": gini_new / gini_old,
    }


def compare(lis, rounds, baseline):
    base_rounds = baseline.groupby(KEY, as_index=False).agg(
        survname_dlw=("survname", "first"), version=("version", "first"))
    rounds = rounds.merge(base_rounds, on=KEY, how="outer", indicator="side")

    new_by = dict(tuple(lis.groupby(KEY)))
    old_by = dict(tuple(baseline.groupby(KEY)))

    stats = []
    for r in rounds.itertuples():
        k = (r.code, r.year)
        if r.side == "left_only":
            stats.append({"status": "new"})
        elif r.side == "right_only":
            stats.append({"status": "not_in_download"})
        else:
            stats.append(compare_round(new_by[k].sort_values("bins"), old_by[k].sort_values("bin")))
    stats = pd.DataFrame(stats, index=rounds.index,
                         columns=["status", "mean_welfare_old",
                                  "mean_welfare_new", "mean_ratio",
                                  "max_rel_diff_welfare",
                                  "max_rel_diff_weight",
                                  "gini_old", "gini_new", "gini_ratio",
                                  "notes"])

    rounds["notes"] = rounds["notes"].fillna("") + stats.pop("notes").astype(object).fillna("")
    rounds = pd.concat([rounds.drop(columns="side"), stats], axis=1)
    rounds["survname"] = rounds["survname"].fillna(rounds["survname_dlw"])

    # rounds only in DLW have no in_pfw / has_cpi: they are in both by construction
    to_upload = rounds["status"].isin(["new", "revised"])
    rounds.loc[to_upload & ~rounds["has_cpi"].fillna(True).astype(bool), "status"] = "needs_cpi"
    rounds.loc[~rounds["in_pfw"].fillna(True).astype(bool), "status"] = "needs_pfw"
    return rounds.drop(columns=["survname_dlw", "in_pfw", "has_cpi"])


def upload_file(lis, comparison):
    todo = comparison.loc[comparison["status"].isin(["new", "revised"]), KEY + ["survname", "status"]]
    up = todo.merge(lis, on=KEY).sort_values(KEY + ["bins"], kind="stable")
    up["share"] = up["weight"] / up.groupby(KEY)["weight"].transform("sum") * 100
    return up[["code", "year", "survname", "status", "bins",
               "welfare", "weight", "share", "min", "max"]]


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--input", help="LIS download CSV (default: newest in 02.data)")
    ap.add_argument("--baseline", help="DLW baseline .dta (default: newest in 02.data/baseline)")
    args = ap.parse_args()
    input_csv = args.input or default_input()
    baseline_dta = args.baseline or default_baseline()
    print(f"LIS download: {input_csv}\nDLW baseline: {baseline_dta}")

    dl = datalib()
    lis = load_download(input_csv)
    baseline = pd.read_stata(baseline_dta)

    requested = requested_rounds(load_pfw(dl), date.today().year)
    requested["in_pfw"] = requested["year"] <= requested["latest_lis_year"]

    rounds = lis.groupby(KEY, as_index=False)["currency"].first()
    rounds = rounds.merge(requested[KEY], on=KEY, how="left", indicator="side")
    not_requested = rounds.loc[rounds["side"] == "left_only", KEY + ["currency"]]
    rounds = rounds.loc[rounds["side"] == "both"].drop(columns="side")
    lis = lis.merge(rounds[KEY], on=KEY)

    rounds = attach_survname(rounds, requested)
    lis, rounds = to_dlw_basis(lis, rounds, load_cur_adj(dl))
    comparison = compare(lis, rounds, baseline)
    comparison = pd.concat([comparison, not_requested.assign(status="not_requested", notes="")])

    cols = ["code", "year", "survname", "status", "version", "currency",
            "mean_welfare_old", "mean_welfare_new", "mean_ratio",
            "max_rel_diff_welfare", "max_rel_diff_weight",
            "gini_old", "gini_new", "gini_ratio", "notes"]
    comparison = comparison[cols].sort_values(KEY).reset_index(drop=True)
    upload = upload_file(lis, comparison)

    os.makedirs(WORK_DIR, exist_ok=True)
    comparison.to_csv(COMPARISON_OUT, index=False, encoding="utf-8")
    upload.to_stata(UPLOAD_OUT, write_index=False,
                    data_label="New and revised LIS rounds, DLW basis, one row per bin")

    print("\n" + comparison["status"].value_counts().to_string())
    sections = [
        (["new", "revised"], "To upload", ["code", "year", "survname", "status", "mean_ratio", "gini_ratio"]),
        (["needs_pfw"], "Not in the PFW: add them to the PFW, then the CPI file, then rerun",
         ["code", "year", "survname", "currency"]),
        (["needs_cpi"], "In the PFW but not in the CPI file: add them, then rerun",
         ["code", "year", "survname", "currency"]),
        (["not_in_download"], "In DLW but not in the download (withdrawn by LIS?)",
         ["code", "year", "survname", "version"]),
    ]
    for statuses, title, cols_ in sections:
        part = comparison[comparison["status"].isin(statuses)]
        if not part.empty:
            print(f"\n{title}:\n" + part[cols_].to_string(index=False))
    noted = comparison[(comparison["notes"] != "") & (comparison["status"] != "not_requested")]
    if not noted.empty:
        print("\nNotes:\n" + noted[["code", "year", "status", "notes"]].to_string(index=False))
    print(f"\nWritten {COMPARISON_OUT} and {UPLOAD_OUT} "
          f"({upload[KEY].drop_duplicates().shape[0]} rounds to upload)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

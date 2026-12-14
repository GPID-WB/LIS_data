"""Build the DLW baseline: every LIS round in datalibweb as one long file.

For each LIS round in the Price Framework (the rounds currently in DLW), load the
latest GMD BIN module from datalibweb and stack them into one long file. The
incoming LIS download is compared against this file to find new and revised
rounds; after an upload, rebuild it (or append the uploaded rounds) so it keeps
matching DLW.

The bins are stored as DLW has them, i.e. already adjusted: euro rounds in the
pre-euro national currency (CPI cur_adj) and ISR before 1992 multiplied by 1000.

Output (paths relative to the repo root):
  02.data/baseline/LIS_baseline_<YYYYMMDD>.dta
      code year survname version bin welfare weight
      (version = DLW folder the bins come from, e.g. USA_2016_CPS-ASEC-LIS_V01_M_V06_A_GMD)
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd

from lis_pfw import datalib, lis_rounds, load_pfw


WORK_DIR = "02.data/work"
BASELINE_OUT = f"{WORK_DIR}/LIS_baseline_{date.today():%Y%m%d}.dta"
WORKERS = 8


def load_round(dl, code, year, survname):
    """Bins of one round from DLW, or the error message."""
    try:
        f = dl.find("GMD", code, year, "BIN", survey=survname)
        bins = dl.read(f, columns=["bins", "welfare", "weight"])
    except Exception as e:  # noqa: BLE001 - report every failure, keep going
        return None, f"{type(e).__name__}: {e}"

    bins = bins.rename(columns={"bins": "bin"}).astype(
        {"bin": int, "welfare": "float64", "weight": "float64"})
    bins.insert(0, "code", code)
    bins.insert(1, "year", year)
    bins.insert(2, "survname", survname)
    bins.insert(3, "version", f.version.folder)
    return bins, None


def main():
    dl = datalib()
    rounds = lis_rounds(load_pfw(dl))[["code", "year", "survname"]]
    print(f"Loading {len(rounds)} LIS rounds from DLW ...")

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda r: load_round(dl, *r),
                                rounds.itertuples(index=False, name=None)))

    loaded = [bins for bins, _ in results if bins is not None]
    failed = [(*r, err) for r, (_, err) in zip(rounds.itertuples(index=False, name=None), results)
              if err is not None]

    baseline = (pd.concat(loaded, ignore_index=True)
                .sort_values(["code", "year", "bin"], kind="stable")
                .reset_index(drop=True))

    n_bins = baseline.groupby(["code", "year"]).size()
    odd = n_bins[n_bins != 1000]
    if not odd.empty:
        print(f"\n{len(odd)} rounds without 1000 bins:")
        print(odd.to_string())

    if failed:
        print(f"\n{len(failed)} rounds could not be loaded:")
        for code, year, survname, err in failed:
            print(f"  {code} {year} {survname}: {err}")

    os.makedirs(BASELINE_DIR, exist_ok=True)
    baseline.to_stata(BASELINE_OUT, write_index=False,
                      data_label="LIS rounds in DLW (GMD BIN), one row per bin")
    print(f"\n{len(loaded)} of {len(rounds)} rounds, {len(baseline):,} bins, written to {BASELINE_OUT}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

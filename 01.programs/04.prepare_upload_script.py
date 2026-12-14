"""Write the Stata do-file that uploads the new and revised LIS rounds to DLW.

Replaces the loop of 05.upload_to_primus.do: instead of looping over a status
file, the do-file lists every round explicitly, one block per round:

    use the round's bins from LIS_upload_<YYYYMMDD>.dta (03.compare_baseline.py)
    primus_gmdupload, country() year() survey() <version> $common_opts

  new      -> verm(01) vera(01)
  revised  -> auto

The do-file stops at the first failed upload. To resume, run it again from that
round's block (everything is set in globals, so a selection runs on its own
once the header has run), or rebuild the baseline and rerun 03 and this script:
the rounds already uploaded then come out unchanged.

pfwid() is the CPI version currently in DLW, i.e. the one 03.compare_baseline.py
checked the rounds against (override with --pfwid).

Output (path relative to the repo root):
  02.data/comparison/LIS_upload_<YYYYMMDD>.do   (same date as the .dta it reads)

Usage:
  python 01.programs/04.prepare_upload_script.py [--input DTA] [--pfwid ID]
  (default: the newest 02.data/comparison/LIS_upload_<YYYYMMDD>.dta)
"""

import argparse
import glob
import os
import re
import sys
from datetime import datetime

import pandas as pd

from lis_pfw import datalib


UPLOAD_DIR = "02.data/comparison"

# as in 05.upload_to_primus.do, without pfwid (added from DLW or --pfwid)
COMMON_OPTS = ("welfare(welfare) welfaretype(INC) weight(weight) weighttype(FW) "
               "module(BIN) hhid(bins) icpbase(2021) proc(16)")

VERSION_OPTS = {"new": "verm(01) vera(01)", "revised": "auto"}


def newest_upload():
    dated = [(m.group(1), f) for f in glob.glob(f"{UPLOAD_DIR}/LIS_upload_*.dta")
             if (m := re.fullmatch(r"LIS_upload_(\d{8})\.dta", os.path.basename(f)))]
    if not dated:
        raise FileNotFoundError(f"no LIS_upload_<YYYYMMDD>.dta in {UPLOAD_DIR}")
    return max(dated)[1]


def current_pfwid():
    """DLW id of the latest CPI version, e.g. Support_2005_CPI_V16_M."""
    f = datalib().find("GMD", "Support", 2005, survey="CPI", kind="raw",
                       filename="Final_CPI_PPP_to_be_used.dta")
    return f.version.folder


def do_file(upload_dta, rounds, pfwid):
    n = len(rounds)
    lines = [
        f"// Upload of {n} LIS rounds to DLW",
        f"// written by 01.programs/04.prepare_upload_script.py on {datetime.now():%d %b %Y %H:%M}",
        f"// from {os.path.basename(upload_dta)}",
        "//",
        "// Stops at the first failed upload: to resume, run the header (down to the",
        "// first round), then run from the failed round's block onward.",
        "",
        "version 16.1",
        "",
        f'use "{os.path.abspath(upload_dta).replace(os.sep, "/")}", clear',
        "keep code year bins welfare weight share",
        "order code year bins welfare weight share",
        "tempfile uploaddata",
        "save `uploaddata'",
        f'local common_opts "{COMMON_OPTS} pfwid({pfwid})"',
        "",
    ]
    for i, r in enumerate(rounds.itertuples(index=False), start=1):
        lines += [
            f"// {i}/{n}: {r.code} {r.year} {r.survname} ({r.status})",
            f'noisily display as text _n "{i}/{n}: {r.code} {r.year} {r.survname} ({r.status})"',
            f'use if code == "{r.code}" & year == {r.year} using `uploaddata\', clear',

            f"primus_gmdupload, country({r.code}) year({r.year}) survey({r.survname}) "
            f"{VERSION_OPTS[r.status]} `common_opts'",
            "",
        ]
    lines += [f'noisily display as result _n "All {n} rounds uploaded"', ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--input", help="LIS_upload_<YYYYMMDD>.dta (default: newest in 02.data/comparison)")
    ap.add_argument("--pfwid", help="pfwid() for primus_gmdupload (default: latest CPI version in DLW)")
    args = ap.parse_args()
    upload_dta = args.input or newest_upload()

    up = pd.read_stata(upload_dta, columns=["code", "year", "survname", "status", "bins"])
    rounds = (up.groupby(["code", "year", "survname", "status"], as_index=False)
              .size().sort_values(["code", "year"], kind="stable"))

    # anything else is a problem upstream (03.compare_baseline.py)
    bad = rounds[~rounds["status"].isin(VERSION_OPTS) | rounds["survname"].isna()
                 | (rounds["survname"] == "") | rounds.duplicated(["code", "year"], keep=False)]
    if not bad.empty:
        print("Rounds that cannot be uploaded (unknown status, no survey acronym, or duplicated):")
        print(bad.to_string(index=False))
        return 1
    odd = rounds[rounds["size"] != 1000]
    if not odd.empty:
        print("Warning: rounds without 1000 bins:\n" + odd.to_string(index=False))

    pfwid = args.pfwid or current_pfwid()
    out = re.sub(r"\.dta$", ".do", upload_dta)
    with open(out, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write(do_file(upload_dta, rounds, pfwid))

    counts = rounds["status"].value_counts().to_dict()
    print(f"{len(rounds)} rounds ({', '.join(f'{v} {k}' for k, v in counts.items())}), "
          f"pfwid({pfwid})\nWritten to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

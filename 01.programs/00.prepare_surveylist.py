"""Build the country-year list for the LIS data extraction from the Price Framework.

Python port of 00.prepare_surveylist.do.

Reads the survey rounds in the Price Framework (PFW), keeps the LIS ones and, for
countries whose latest PFW round is LIS, extends the list year by year up to the
current year, so the LIS repository can be checked for:
  * updates to the historic rounds we already have, and
  * new rounds beyond the last one in the PFW.

Outputs (paths relative to the repo root, like get_survey_list.py):
  02.data/surveylist.dta  survey list before the ISO2 merge (as in the do-file)
  02.data/01.LIS_1000bins_<MonYYYY>.R
                          copy of 01.programs/01.LIS_1000bins.R with the dataset
                          names filled into its SURVEY_LIST line, ready to run
"""

from datetime import date

from lis_pfw import ISO2, load_pfw, requested_rounds


SURVEYLIST_DTA = "02.data/surveylist.dta"
LIS_SCRIPT = "01.programs/01.LIS_1000bins.R"
# the template line in LIS_SCRIPT that gets replaced by the list
TEMPLATE_LINE = "surveys <- c() # SURVEY_LIST: 00.prepare_surveylist.py fills in this line"
# same month-year stamp as the CSV that the R script writes (Jan2026, ...)
LIS_SCRIPT_OUT = f"02.data/01.LIS_1000bins_{date.today():%b%Y}.R"


def dataset_name(code, year):
    # LIS dataset names: lowercase ISO2 + two-digit year + "h", e.g. au01h
    return f"{ISO2[code].lower()}{year % 100:02d}h"


def write_lis_script(names):
    """Copy the LIS script, replacing its TEMPLATE_LINE with the names."""
    with open(LIS_SCRIPT, encoding="utf-8", newline="") as fh:
        script = fh.read()
    eol = "\r\n" if "\r\n" in script else "\n"  # keep the file's line endings

    # one line per country, e.g.  "au81h","au85h",...
    by_country = {}
    for n in names:
        by_country.setdefault(n[:2], []).append(f'"{n}"')
    rows = f",{eol}  ".join(",".join(v) for v in by_country.values())
    surveys = f"surveys <- c({eol}  {rows}{eol})"

    n = script.count(TEMPLATE_LINE)
    if n != 1:
        raise ValueError(f"Expected one template line in {LIS_SCRIPT}, found {n}: {TEMPLATE_LINE}")
    script = script.replace(TEMPLATE_LINE, surveys)

    with open(LIS_SCRIPT_OUT, "w", encoding="utf-8", newline="") as fh:
        fh.write(script)


def main():
    current_year = date.today().year

    lis = requested_rounds(load_pfw(), current_year)
    lis.to_stata(SURVEYLIST_DTA, write_index=False)

    names = list(dict.fromkeys(dataset_name(c, y) for c, y in zip(lis["code"], lis["year"])))
    write_lis_script(names)

    n_current = lis.loc[lis["current_lis"], "code"].nunique()
    print(f"{len(names)} LIS datasets for {lis['code'].nunique()} countries "
          f"({n_current} currently using LIS, extended to {current_year})")
    print(f"Written to {LIS_SCRIPT_OUT}")


if __name__ == "__main__":
    main()

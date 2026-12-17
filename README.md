# LIS Data Process

> NOTE: the process/scripts were simplified and updated. The old files and description can be found in the history under the tag [martha](https://github.com/GPID-WB/LIS_data/releases/tag/martha).

## Step 1: Prepare data-extraction script with the list of survey-rounds
- Run `00.prepare_surveylist.py`. It will generate a copy of `01.LIS_1000bins.R` with an explicit list of all surveys that we already have in the Price Framework, plus all the new years for the countries that currently use LIS as the main source. 

## Step 2: Extract 1000 bin data from LISSY
- Upload and run `01.LIS_1000bins_<date>.R` in Lissy.
- This file will calculate 1000 bins for each of the survey-years in the request, and append them.
- Simply update the personal saving folder at the bottom of the code. The rest of the code can stay exactly as it is (note that we use "disposable household income" `dhi` as welfare).
- Currently LIS requires each authorized focal-point from the WB to have their own credentials. They will open a folder under the person's name (i.e `mviver/`) inside their own institution's drive, where you can save output files. LIS then shares the specific files saved upon request.
- The output file may be large, so LIS will give you access to download it through their client site: <https://ftps.lisdatacenter.org>. They will create a user and password to log in, on a by-person basis.

## Step 3: Run comparisons to identify revised or new rounds
- Run `02.build_baseline.py` to consturct a local copy of currently released data for all LIS rounds on `datalibweb`.
- Run `03.compare_baseline.py`. The data for surveys marked by status `new` or `revised` will be put together to be uploaded. 
- If any survey round gets status `needs_pfw` or `needs_cpi`, corresponding entry must be added to the Price Framework first, and then re-run the comparison script.

## Step 4: Upload identified rounds.
- Run `04.prepare_upload_script.py` to generate a do file listing each revised or new data round to upload.
- Run the generated script in Stata, it requires working `primus_gmdupload` (active token) as well as appropriate uploader role.

## Optional: Adding new survey/country not in our list yet. 
- Run `get_survey_list.py` to download the latest list of surveys available on LIS. The script will identify any new entris that must get an acronym first so that it can be added to the Price Framework.
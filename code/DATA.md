# Data sources (topic 20)

Hashes and sizes of every file used are in `results/data_manifest.csv`, written by `code/fetch_data.sh`.
Raw files live in `data/raw/` and are not committed.

| Source | URL | Fetched | Access | Terms |
|---|---|---|---|---|
| FAA Service Difficulty Reports, yearly CSV 2004-2026 (23 files, latin-1) | Page https://www.faa.gov/av-info/download_SDR ; files https://external.apic4e.faa.gov/sdrs/retrieve/SDR-YYYY.csv | 2026-12-06 02:00 UTC (2026-12-05 CST) | Plain curl, HTTP 200 | No terms text found on the download page (only a site privacy link); UNVERIFIED. Narratives are operator-submitted, so the artifact releases identifiers and codes only (C12). |
| NTSB aviation accident database, avall.zip (avall.mdb, page date 2026-12-01, 97,442,775 bytes) | Page https://data.ntsb.gov/avdata ; file https://data.ntsb.gov/avdata/FileDirectory/DownloadFile?fileID=C%3A%5Cavdata%5Cavall.zip | 2026-12-06 02:00 UTC | Plain curl, HTTP 200 | No terms text on the page (per REPORT.md); UNVERIFIED. The bulk download moves to an API on April 5, 2027, so this snapshot is frozen for the study. |
| FAA Releasable Aircraft Database (MASTER, DEREG, ACFTREF) | Page https://www.faa.gov/licenses_certificates/aircraft_certification/aircraft_registry/releasable_aircraft_download ; file https://registry.faa.gov/database/ReleasableAircraft.zip ; layout https://registry.faa.gov/database/ardata.pdf | NOT FETCHED | registry.faa.gov returns HTTP 403 "Access Denied" to curl for the zip, ardata.pdf and robots.txt (2026-12-05). Not worked around. | UNVERIFIED |

## Manual step (blocks G0)

1. In a browser, open the FAA registry download page above and download `ReleasableAircraft.zip` and `ardata.pdf`.
2. Save both into `paper/20-sdr-ntsb-linkage/data/raw/registry/` with those exact names.
3. Re-run `code/run_all.sh`; the manifest records their hashes.

## Fields used

- SDR: DifficultyDate, SubmissionDate, SDRType, JASCCode, RegistryNNumber, AircraftMake, AircraftModel, AircraftSerialNumber, AircraftTotalTime, OperatorDesignator, OperatorControlNumber.
- NTSB (names confirmed in the eADMSPUB_DataDictionary table inside avall.mdb, saved to data/interim/ntsb_data_dictionary.csv): events.ev_id, ev_type, ev_date, ev_year; aircraft.Aircraft_Key, regis_no, far_part, acft_make, acft_model, acft_serial_no (varchar 20, "The full aircraft serial number, as assigned by the manufacturer or certificator."), acft_year, afm_hrs; Findings.category_no, subcategory_no, finding_code.
- Registry: UNVERIFIED until ardata.pdf is opened (condition C2).

## Registry update (2026-12-05)

- ReleasableAircraft.zip downloaded in a browser (Dec 4 2026 build): MASTER.txt, DEREG.txt, ACFTREF.txt, ENGINE.txt, DOCINDEX.txt, DEALER.txt, RESERVED.txt.
- ardata.pdf was not available; field names were read from the header rows of each file.
- MASTER fields used: N-NUMBER, SERIAL NUMBER, MFR MDL CODE, YEAR MFR, CERT ISSUE DATE, CERTIFICATION, STATUS CODE.
- DEREG fields used: N-NUMBER, SERIAL-NUMBER, MFR-MDL-CODE, YEAR-MFR, CERT-ISSUE-DATE, CANCEL-DATE, CERTIFICATION, STATUS-CODE.
- ACFTREF fields used: CODE, MFR, MODEL.
- Field meanings beyond the header names are UNVERIFIED (no layout document opened).
- Owner names and addresses are never read.

## Registry use in the linkage (2026-12-05, run 2)

- ACFTREF MFR (full manufacturer string) is joined by MFR MDL CODE for the make-agreement rule.
- SHA-256 and size of ReleasableAircraft.zip are in results/data_manifest.csv.
- FAA registry terms of use were not found (page not re-opened in this run); UNVERIFIED. The artifact will hold identifiers and codes only (C12); results/handcheck/ holds NTSB operator names and is internal only.

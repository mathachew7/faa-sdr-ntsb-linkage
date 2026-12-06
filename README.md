# faa-sdr-ntsb-linkage

Code for a record-linkage study between FAA Service Difficulty Reports (SDRs) and NTSB accident records.

The study measures how often a join on registration number (N-number) alone links an SDR to an accident record of a different airframe, because N-numbers are reassigned over time, and what date-aware rules built on the public FAA aircraft registry remove.

## Data
Three public sources: FAA SDR yearly files, the NTSB avall database, and the FAA releasable aircraft registry.
See `code/DATA.md` for sources, snapshot dates, checksums and the one manual download.
No raw data is stored in this repository.

## Layout
- `code/fetch_data.sh`: downloads the SDR and NTSB files and checks their hashes.
- `code/extract.py`: reads the NTSB Access database and writes slim tables.
- `code/g0_gate.py`: data gate (field coverage and counts) before any linkage.
- `code/common.py`: paths, N-number, serial and make normalization, Wilson intervals.
- `code/config.json`: thresholds and rules, frozen before linkage.
- `code/registry.py`, `code/tenure.py`, `code/linkers.py`: registry airframe key, N-number tenures and the L0, L1, L2 linkers.
- `code/tests/`: unit tests.

The remaining analysis stages will be added in later commits.

## Requirements
Python 3.11 and the packages in `requirements.txt`. `mdb-tools` is needed to read the NTSB database.

## License
MIT for the code. The data files are U.S. government works.

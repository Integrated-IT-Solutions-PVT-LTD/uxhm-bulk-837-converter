# Installing the converter on a server

Last verified: 2026-12-21 on Ubuntu 24.04 (Python 3.12), server `homecaremulti`. The same code runs on `php84` under a system service (`/var/www/uxhm-bulk-837-converter`, unit `edi-converter`).

The converter has no login and keeps uploaded files in memory. Bind it to `127.0.0.1` only. The Laravel app calls it on the same machine (`EDI_CONVERTER_URL`, default `http://127.0.0.1:8001`).

## What it does
`POST /upload` (CSV) then `POST /convert` with `{"file_id": "...", "claim_type": "I"}` then `GET /download/{file_id}`.
`claim_type` `I` builds an institutional (837I, `005010X223A2`) file with `backend/x837i.py`; `P` (default) builds the older professional file. The 837I rules follow the eMedNY Transaction Information Companion Guide v5.2.1.
CSV columns for 837I: see `REQUIRED_COLUMNS` in `backend/x837i.py` and the example `backend/sample_claims_837i.csv`. Bad data is refused with HTTP 422 and a row-numbered reason, never defaulted.

## Prerequisites (needs an admin, once)
```bash
sudo apt-get install -y python3.12-venv python3-pip
```
Without `python3-venv` the virtualenv cannot be created and the server has no pip.

## Install (no root needed)
```bash
cd ~
git clone --branch feat/837i-generator https://github.com/Integrated-IT-Solutions-PVT-LTD/uxhm-bulk-837-converter.git edi-converter
cd edi-converter
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
```

## Run as a user service
```bash
mkdir -p ~/.config/systemd/user
cp deploy/edi-converter.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now edi-converter
loginctl enable-linger "$USER"
```
`enable-linger` keeps the service running after logout and across reboots.

## Check
```bash
systemctl --user is-active edi-converter
curl -s localhost:8001/health
cd ~/edi-converter/backend && ../.venv/bin/python -m pytest -q test_x837i.py
```
Expected: `active`, `{"status":"healthy"}`, all tests pass (they include a pyx12 structure check).

## Update
```bash
cd ~/edi-converter && git pull && .venv/bin/pip install -r backend/requirements.txt && systemctl --user restart edi-converter
```

## Roll back
`git checkout <previous commit>` in `~/edi-converter`, then `systemctl --user restart edi-converter`.

## Troubleshooting
- `status=203/EXEC` on a system unit: the virtualenv or `uvicorn` is missing. Recreate `.venv` and reinstall the requirements (this stopped `php84` from 2026-11-12 until 2026-12-21).
- HTTP 422 from `/convert`: a data problem; the response `detail` names the row and column.
- The app says the 837 file service is not available: the service is down or `EDI_CONVERTER_URL` is wrong.

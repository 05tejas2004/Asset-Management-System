# Davangere Smart City Asset Management System — V10

Standalone Python and SQLite application for serialized assets, locations, transfers, repairs, replacement cycles, and daily reports.

> Privacy: Never commit production databases, live equipment inventories, credentials, or asset photographs to a public repository.

## Features

- Manual asset registration and Excel/CSV bulk import
- Store Room, Field Room and field-site locations
- Hierarchical parent/child sites and location filters
- ICCC/PCC/BMS and custom Assigned System names
- Asset movements, audit remarks, and repair duration
- Replacement cycles that retain an asset tag without increasing asset count
- Mandatory photograph for discarded equipment
- Clickable dashboard KPIs including replacement and discard counts
- Daily reports and data-table search

## Windows setup

Python 3.12+ required. This application uses Python's standard library and SQLite.

1. For new installations run `./SETUP_FIRST_TIME.bat` (in PowerShell: `.\SETUP_FIRST_TIME.bat`) and create the administrator.
2. Run `.\START_APPLICATION.bat`.
3. Open http://127.0.0.1:8000.

For upgrades, back up `data/assets.sqlite3` and compare custom local source edits. Do not re-run first-time setup on an existing production database.

## Validation

```powershell
python -m unittest discover -s tests -q
python -m py_compile app.py db.py ui.py bulk_import.py
```

## Locations

Old Google Sheet locations are not reseeded on startup. `DELETE_UNUSED_LOCATIONS.py` can back up and remove unused custom locations after confirmation; referenced locations remain protected.

## Further information

See [V10 release and upgrade notes](README_LATEST_V10.md).

## Security

Use a private repository for live municipal deployments. Before internet deployment, configure HTTPS, appropriate access controls, strong credentials, and tested backups. `.gitignore` prevents some new files from being staged, but cannot remove already tracked secrets or erase Git history.
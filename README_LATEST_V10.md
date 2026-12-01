# Davangere Smart City Asset Management — consolidated V10

Built from the V9 source package, retaining V3-V9 features, with the following latest adjustments:

- Local text/column search box on each rendered table (in addition to existing server-side Asset Register filters).
- Dashboard clickable KPI cards: active, installed, spares, faulty/repair, new today, movements today, discarded, replacement cycles.
- Movement History uses initialized serial-number lookup and supports Today filtering.
- Discard requires a valid photo server-side; thumbnails appear with the corresponding movement-event record.
- Grouped parent locations and child camera points; assignment systems ICCC/PCC/BMS plus manually entered systems.
- Replacement cycles retain the existing asset tag and do not increase asset count.
- Excel/CSV bulk importer retains blank-field defaults, distinct asset title/location, and original location option.
- Old Google Sheet location CSV is disabled: startup will not re-add hundreds of former spreadsheet locations.
- DELETE_UNUSED_LOCATIONS.py optionally deletes only unused custom locations after an automatic SQLite backup and confirmation; locations used by assets/history/groups remain intact.

## Upgrade on Windows

1. Stop your existing application (Ctrl+C) and make a **full backup** of your existing application directory and `data/assets.sqlite3`.
2. Unzip this package to a **new folder**. Do not overwrite your working application.
3. Copy your real `data/assets.sqlite3` from the old version into the new folder's `data/` directory. Copy any separate report files if needed.
4. Use `python -m unittest discover -s tests -q` for a regression check (use a test database, never production for experiments).
5. Run `START_APPLICATION.bat`; sign in and verify dashboard, assets, groups, assignments, movement history, photos, and repairs.
6. To remove unused old/custom locations, **stop the server** then run `python DELETE_UNUSED_LOCATIONS.py`. Review preview and enter `DELETE UNUSED LOCATIONS`. Asset-linked locations cannot be removed by this tool.

## Important notes

- Neither a production database nor live user accounts are included in this package.
- Prior edits manually made to your local V6/V8/V9 source files (not uploaded here) **cannot be merged automatically**. Compare those files with this package before deployment.
- The table search filters currently displayed rows, not records that the server did not load. Use Asset Register server-side filters for database-wide search.
- Existing historical locations remain in a copied database until you deliberately run the cleanup script; no live user database has been modified.
- Location cleanup never deletes locations referenced by assets, movement records, repair records, or grouping links.

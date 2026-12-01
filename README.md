# Davangere Smart City Asset Management System — Version 3.0

**Standalone manual asset register.** No Google Sheet sync or source inventory importer is present in this version. Uses Python standard library and SQLite, runs locally on Windows, and includes both user-provided Smart City logos.

## Windows installation

1. Extract ZIP to a permanent folder. Install Python 3.12+ (Python 3.14 is acceptable).
2. From PowerShell in the extracted `Davangere_Smart_City_Asset_Management` directory, run `./SETUP_FIRST_TIME.bat` (PowerShell spelling ` .\SETUP_FIRST_TIME.bat`), and create the Administrator account. **Do not repeat first-time setup on an existing user database.**
3. Run `.\START_APPLICATION.bat`, then visit http://127.0.0.1:8000 and log in.
4. Add Manager accounts under Users & Roles; no default account credentials are provided.

**No pip install or requirements.txt is needed.** The database is at `data/assets.sqlite3` and is created automatically. Keep the application console open while using the portal.

## Daily workflow

1. **Spares & Stock → Receive New Item** (also Asset Register → Add Asset): enter item name, actual manufacturer serial number, manufacturer, model, category, condition, mandatory comments, and choose **Store Room** or **Field Room** as the first location. Optional photo: actual JPEG, PNG or WebP, maximum 3MB. Every new physical unit has its own record, never just a count.
2. **Movement History → Select Item by Serial Number**: search exact manufacturer serial or DSCL asset tag; select **Choose Movement**.
3. Select the movement type and destination. Supported paths: Store Room → Field Room; Field Room → Store Room; either stock room → installed site; installed site → another installed site; installed site → stock room. Create field sites first in Locations. Comments are mandatory. Movement photos are optional.
4. **Send to Repair** from an asset's detail screen: enter repair vendor and remarks. The asset moves to Sent for Repair and appears under **Repair Tracking**, which counts elapsed days. The same device cannot be moved while away.
5. **Repair Tracking → Return to Stock**: choose **Store Room** or **Field Room**, provide remarks. This closes the open repair record and makes the same serial available as spare stock.
6. **Discard** is a separate, commented movement that takes equipment out of usable stock and prevents further transfers. Do not use discard as a substitute for a repair return.
7. Asset Register has a **Latest Movement & Edit Log** immediately below the register; complete history is under Movement History and each individual asset page.
8. **Daily EOD Report** shows registered assets, status/location summaries, transfers, outstanding repairs as of the selected date, and audit events. Export CSV, JSON, or print to PDF.

## Migrating from the earlier Google Sheet version (V2)

**Always stop both versions and BACK UP your old `data/assets.sqlite3`, reports, and any backups before changing code.**

- For a *new, empty* system: install V3 in a clean directory and create a new administrator; this starts with **zero assets** and **no Google Sheet data**.
- To preserve manually entered assets and users from an existing V2 database: extract V3 to a new directory, copy only your backed-up `data/assets.sqlite3` into its `data/` folder, then run V3. Existing registered records are preserved; the former Google Sheet screens and import functionality are removed.
- If the old V2 database contains preloaded Google Sheet assets, run `.\REMOVE_OLD_GOOGLE_SHEET_DATA.bat` **only after confirming** you want to purge the **untouched imported devices**. This script makes another database backup and requires typing `REMOVE-UNTOUCHED`. It leaves manual assets and imported devices with later movement/edits untouched to protect audit history. When a modified imported device remains, review it manually and archive it with a reason if necessary. Original sheet data that has not been linked to a modified device is removed.
- This cleanup does not erase separate copies of the original workbook or preexisting report snapshots; remove those independently in accordance with your records policy. V3 package itself contains no source workbook or spreadsheet-derived inventory.

## Access and controls

- **Administrator:** users and inventory management.
- **Asset Manager:** add, edit descriptive details, transfer, dispatch to repair, return to room, discard, archive, and add locations/categories.
- **Viewer:** read-only.
- Serial numbers are unique (case-insensitively), required on new registrations. Transfer direction and room restrictions are checked by the database layer. Edits cannot bypass movements to change locations or status. Comments require at least 5 characters.
- Photos are optional and stored as private authenticated SQLite BLOBs; not publicly accessible without login.
- Deletion from active stock is an archive operation retaining event history, not physical SQL deletion.

## Operations and security

- Run `python app.py backup` for an on-demand SQLite-safe backup. Run `python app.py end-of-day` for a JSON report snapshot. `SCHEDULE_EOD_WINDOWS.ps1` provides optional scheduling support.
- Test the application on one PC first. Before government production deployment, arrange a security audit, HTTPS/reverse proxy, off-machine backup, access control, and full reconciliation against physical stock.
- SQLite and the built-in server are intended for a trusted local workstation or controlled internal evaluation, not an Internet-facing multi-site production service.

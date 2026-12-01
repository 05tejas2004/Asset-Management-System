"""One-time operator-controlled cleanup for unused locations.

Does not delete any location referenced by ANY foreign key in the database.
Does not alter assets, movement events, photos, spare transactions, repair records.
Retains Store Room / Field Room / Repair / Discard / Different system locations.

Run only with the web application stopped. Creates a consistent SQLite backup.
"""
import sqlite3
from pathlib import Path
from datetime import datetime

ROOT=Path(__file__).resolve().parent
DB=ROOT/'data'/'assets.sqlite3'
PROTECTED={'STORE','FIELD','REPAIR','DISCARD','BULK-DIFFERENT'}
if not DB.exists():
    raise SystemExit(f'No database found: {DB}')
with sqlite3.connect(DB) as conn:
    conn.execute('PRAGMA foreign_keys=ON')
    backup=DB.with_name('assets_before_location_cleanup_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.sqlite3')
    with sqlite3.connect(backup) as target: conn.backup(target)
    print('Database backup:',backup)
    refs=[]
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        quoted_table='"'+table.replace('"','""')+'"'
        for item in conn.execute(f'PRAGMA foreign_key_list({quoted_table})'):
            if item[2].lower()=='locations':
                refs.append((table,item[3]))
    rows=conn.execute('SELECT id, code, name FROM locations ORDER BY name').fetchall()
    removable=[];preserved=[]
    for loc_id,code,name in rows:
        if code in PROTECTED:
            preserved.append((name,'system location'))
            continue
        blockers=[]
        for table,col in refs:
            t='"'+table.replace('"','""')+'"';c='"'+col.replace('"','""')+'"'
            number=conn.execute(f'SELECT COUNT(*) FROM {t} WHERE {c}=?',(loc_id,)).fetchone()[0]
            if number: blockers.append(f'{table}: {number}')
        if blockers: preserved.append((name,', '.join(blockers)))
        else:removable.append((loc_id,name))
    print(f'All locations: {len(rows)} | Eligible unused custom locations: {len(removable)} | Preserved: {len(preserved)}')
    for loc_id,name in removable[:20]: print('  DELETE:',name)
    if len(removable)>20:print(' ...',len(removable)-20,'more eligible')
    for name,why in preserved[:20]:print('  KEEP:',name,'[',why,']')
    if not removable:raise SystemExit('Nothing to delete.')
    if input('Type DELETE UNUSED LOCATIONS to proceed: ').strip() != 'DELETE UNUSED LOCATIONS':
        raise SystemExit('Cancelled; no locations deleted.')
    with conn:
        for loc_id,name in removable:
            conn.execute('DELETE FROM locations WHERE id=?',(loc_id,))
    print(f'Deleted {len(removable)} unused locations. Existing asset-linked locations retained.')

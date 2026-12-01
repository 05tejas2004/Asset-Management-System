"""SQLite data layer. All inventory writes run inside a single SQLite transaction."""
import os
from contextlib import contextmanager
import json
import hmac
import hashlib
import secrets
import sqlite3
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get('DASCAM_DB', str(ROOT / 'data' / 'assets.sqlite3')))
IST = timezone(timedelta(hours=5, minutes=30))

CATEGORIES = [
    ('CCTV / Fixed Camera', 'SURVEILLANCE'), ('PTZ Camera', 'SURVEILLANCE'),
    ('ANPR Camera', 'ITMS'), ('Red Light Violation Detection', 'ITMS'),
    ('Traffic Signal Controller', 'ITMS'), ('Traffic Signal / LED', 'ITMS'),
    ('Video Management Server', 'ICCC'), ('Recording / NVR / Storage', 'ICCC'),
    ('Workstation / Monitor', 'ICCC'), ('Network Switch', 'NETWORK'),
    ('Router / Firewall', 'NETWORK'), ('Fiber / SFP / Media Converter', 'NETWORK'),
    ('UPS / Battery / Power Supply', 'POWER'), ('Solar / Electrical Equipment', 'POWER'),
    ('Display / Video Wall', 'ICCC'), ('Pole / Junction Box / Cabinet', 'FIELD'),
    ('Cable / Connector / Accessory', 'SPARES'), ('Other Smart City Equipment', 'OTHER')
]
STATUSES = ('INSTALLED', 'SPARE', 'FAULTY', 'UNDER_REPAIR', 'IN_TRANSIT', 'DISCARDED', 'ARCHIVED')
CONDITIONS = ('GOOD', 'FAIR', 'DAMAGED', 'NOT_TESTED')
KINDS = ('STORE_ROOM', 'FIELD_ROOM', 'FIELD_SITE', 'ICCC', 'REPAIR_CENTER', 'OTHER')


def now():
    return datetime.now(IST).isoformat(timespec='seconds')


def today():
    return datetime.now(IST).date().isoformat()


@contextmanager
def db_connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=20)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=20000')
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with db_connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
          fullname TEXT NOT NULL, password_hash TEXT NOT NULL,
          role TEXT NOT NULL CHECK (role IN ('admin','manager','viewer')),
          active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
          csrf_token TEXT NOT NULL, expires_at INTEGER NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS locations (
          id INTEGER PRIMARY KEY, code TEXT NOT NULL COLLATE NOCASE UNIQUE,
          name TEXT NOT NULL COLLATE NOCASE UNIQUE, kind TEXT NOT NULL,
          address TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS categories (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
          domain TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assets (
          id INTEGER PRIMARY KEY, asset_tag TEXT COLLATE NOCASE UNIQUE,
          serial_number TEXT COLLATE NOCASE UNIQUE,
          asset_name TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id),
          manufacturer TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
          location_id INTEGER NOT NULL REFERENCES locations(id),
          status TEXT NOT NULL DEFAULT 'SPARE', condition TEXT NOT NULL DEFAULT 'NOT_TESTED',
          install_point TEXT NOT NULL DEFAULT '', purchase_date TEXT NOT NULL DEFAULT '',
          warranty_until TEXT NOT NULL DEFAULT '', supplier TEXT NOT NULL DEFAULT '',
          invoice_number TEXT NOT NULL DEFAULT '', value_inr REAL,
          notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL, archived_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS asset_events (
          id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES assets(id),
          event_type TEXT NOT NULL, before_json TEXT, after_json TEXT NOT NULL,
          remarks TEXT NOT NULL, actor_id INTEGER NOT NULL REFERENCES users(id),
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_assets_location ON assets(location_id);
        CREATE INDEX IF NOT EXISTS idx_asset_events_day ON asset_events(created_at);
        CREATE INDEX IF NOT EXISTS idx_asset_events_asset ON asset_events(asset_id,id);
        CREATE TABLE IF NOT EXISTS spares (
          id INTEGER PRIMARY KEY, sku TEXT NOT NULL COLLATE NOCASE UNIQUE,
          name TEXT NOT NULL, category_id INTEGER NOT NULL REFERENCES categories(id),
          unit TEXT NOT NULL DEFAULT 'Nos', manufacturer TEXT NOT NULL DEFAULT '',
          model TEXT NOT NULL DEFAULT '', reorder_level INTEGER NOT NULL DEFAULT 0,
          notes TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS spare_balances (
          spare_id INTEGER NOT NULL REFERENCES spares(id),
          location_id INTEGER NOT NULL REFERENCES locations(id),
          quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
          PRIMARY KEY(spare_id,location_id)
        );
        CREATE TABLE IF NOT EXISTS spare_movements (
          id INTEGER PRIMARY KEY, transfer_ref TEXT NOT NULL,
          spare_id INTEGER NOT NULL REFERENCES spares(id),
          location_id INTEGER NOT NULL REFERENCES locations(id),
          other_location_id INTEGER REFERENCES locations(id),
          qty_delta INTEGER NOT NULL, movement_type TEXT NOT NULL,
          reference_number TEXT NOT NULL DEFAULT '', remarks TEXT NOT NULL,
          actor_id INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_spare_moves_day ON spare_movements(created_at);
        CREATE INDEX IF NOT EXISTS idx_spare_moves_item ON spare_movements(spare_id,id);
        CREATE TABLE IF NOT EXISTS asset_photos (
          id INTEGER PRIMARY KEY,asset_id INTEGER NOT NULL REFERENCES assets(id),
          event_id INTEGER REFERENCES asset_events(id),
          mime_type TEXT NOT NULL,photo_bytes BLOB NOT NULL,created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS asset_repairs (
          id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES assets(id),
          sent_at TEXT NOT NULL, sent_by INTEGER NOT NULL REFERENCES users(id),
          sent_remarks TEXT NOT NULL, repair_destination TEXT NOT NULL,
          returned_at TEXT, returned_by INTEGER REFERENCES users(id),
          return_remarks TEXT, return_location_id INTEGER REFERENCES locations(id)
        );
        CREATE INDEX IF NOT EXISTS idx_asset_repairs_asset ON asset_repairs(asset_id,id);
        CREATE TABLE IF NOT EXISTS master_audit (
          id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES users(id),
          action TEXT NOT NULL, object_type TEXT NOT NULL, object_id INTEGER NOT NULL,
          details TEXT NOT NULL, created_at TEXT NOT NULL
        );
        ''')
        c.execute("INSERT OR IGNORE INTO locations(code,name,kind,address,created_at) VALUES ('STORE','Store Room','STORE_ROOM','Primary spare stockroom',?)", (now(),))
        c.execute("INSERT OR IGNORE INTO locations(code,name,kind,address,created_at) VALUES ('FIELD','Field Room','FIELD_ROOM','Field spare stockroom',?)", (now(),))
        c.execute("INSERT OR IGNORE INTO locations(code,name,kind,address,created_at) VALUES ('REPAIR','Sent for Repair','REPAIR_CENTER','External repair vendor / workshop',?)", (now(),))
        c.execute("INSERT OR IGNORE INTO locations(code,name,kind,address,created_at) VALUES ('DISCARD','Discarded / Decommissioned','OTHER','Permanent disposal holding location',?)", (now(),))
        # Explicit holding labels for incomplete bulk-import data. Do not infer a real site.
        c.execute("INSERT OR IGNORE INTO locations(code,name,kind,address,created_at) VALUES ('BULK-DIFFERENT','Different','FIELD_SITE','Location not provided at import; verify manually',?)", (now(),))
        c.execute("INSERT OR IGNORE INTO categories(name,domain,created_at) VALUES ('Different','UNCLASSIFIED',?)", (now(),))
        # V10: do not re-create historical spreadsheet locations on startup.
        # Current locations and existing asset relationships remain untouched.
        # Add the workbook's equipment groups as selectable categories, not asset records.
        for group in ('ATCS','Network','Amnex','e-learning center devices','Servers','Helpdesk',
                      'Field components','Other components','Workstations','Building devices','KIOSK'):
            c.execute('INSERT OR IGNORE INTO categories(name,domain,created_at) VALUES (?,?,?)',
                      (group,'SMART_CITY',now()))
        if 'registered_on' not in [x['name'] for x in c.execute('PRAGMA table_info(assets)')]:
            c.execute("ALTER TABLE assets ADD COLUMN registered_on TEXT NOT NULL DEFAULT ''")
        # V7: parent-child location hierarchy and equipment custody.
        cols={r['name'] for r in c.execute('PRAGMA table_info(locations)')}
        if 'parent_id' not in cols:
            c.execute('ALTER TABLE locations ADD COLUMN parent_id INTEGER REFERENCES locations(id)')
        assetcols={r['name'] for r in c.execute('PRAGMA table_info(assets)')}
        for col in ('assigned_system','assigned_to'):
            if col not in assetcols:
                c.execute(f"ALTER TABLE assets ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        c.execute('''CREATE TABLE IF NOT EXISTS replacement_cycles (
          id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL REFERENCES assets(id),
          old_serial TEXT NOT NULL, new_serial TEXT NOT NULL,
          old_manufacturer TEXT NOT NULL, new_manufacturer TEXT NOT NULL,
          old_model TEXT NOT NULL, new_model TEXT NOT NULL,
          old_condition TEXT NOT NULL, new_condition TEXT NOT NULL,
          repair_id INTEGER REFERENCES asset_repairs(id),
          return_location_id INTEGER NOT NULL REFERENCES locations(id),
          reason TEXT NOT NULL, actor_id INTEGER NOT NULL REFERENCES users(id),
          created_at TEXT NOT NULL
        )''')
        c.execute('CREATE INDEX IF NOT EXISTS idx_replacements_asset ON replacement_cycles(asset_id,id)')
        # No automatic parent or child location creation. Managers may group
        # existing sites through Grouped Locations after registering them.
        for name, domain in CATEGORIES:
            c.execute('INSERT OR IGNORE INTO categories(name,domain,created_at) VALUES (?,?,?)',(name,domain,now()))


def password_make(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256',password.encode('utf8'),salt,330_000)
    return 'pbkdf2_sha256$330000$'+salt.hex()+'$'+digest.hex()


def password_ok(password, encoded):
    try:
        algo, iterations, salt, expected = encoded.split('$')
        if algo!='pbkdf2_sha256': return False
        calculated=hashlib.pbkdf2_hmac('sha256',password.encode('utf8'),bytes.fromhex(salt),int(iterations))
        return hmac.compare_digest(calculated,bytes.fromhex(expected))
    except (ValueError,TypeError):
        return False


def create_admin(username, fullname, password):
    if len(password)<10:
        raise ValueError('Administrator password must contain at least 10 characters.')
    with db_connect() as c:
        existing = c.execute("SELECT COUNT(*) AS n FROM users WHERE role='admin'").fetchone()['n']
        if existing:
            raise ValueError('An administrator already exists. Create further users inside the app.')
        c.execute('INSERT INTO users(username,fullname,password_hash,role,created_at) VALUES (?,?,?,?,?)',
                  (username.strip(),fullname.strip(),password_make(password),'admin',now()))


def new_session(user_id):
    token=secrets.token_urlsafe(36)
    csrf=secrets.token_urlsafe(32)
    with db_connect() as c:
        c.execute('DELETE FROM sessions WHERE expires_at < ?', (int(time.time()),))
        c.execute('INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at,created_at) VALUES (?,?,?,?,?)',
                  (hashlib.sha256(token.encode()).hexdigest(),user_id,csrf,int(time.time())+8*3600,now()))
    return token


def session_user(token):
    if not token: return None
    with db_connect() as c:
        row=c.execute('''SELECT u.*,s.csrf_token FROM sessions s JOIN users u ON u.id=s.user_id
                         WHERE s.token_hash=? AND s.expires_at>? AND u.active=1''',
                      (hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
    return dict(row) if row else None


def remove_session(token):
    if token:
        with db_connect() as c:
            c.execute('DELETE FROM sessions WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),))


def audit_master(c, actor, action, kind, object_id, details):
    c.execute('INSERT INTO master_audit(actor_id,action,object_type,object_id,details,created_at) VALUES (?,?,?,?,?,?)',
              (actor,action,kind,object_id,details,now()))


def asset_state(c, asset_id):
    row=c.execute('''SELECT a.*, ca.name AS category_name, l.name AS location_name
                     FROM assets a JOIN categories ca ON ca.id=a.category_id
                     JOIN locations l ON l.id=a.location_id WHERE a.id=?''',(asset_id,)).fetchone()
    if not row:return None
    result=dict(row)
    photo=c.execute('SELECT id FROM asset_photos WHERE asset_id=? ORDER BY id DESC LIMIT 1',(asset_id,)).fetchone()
    result['latest_photo_id']=photo['id'] if photo else None
    return result


def save_asset_photo(asset_id,data,mime_type):
    with db_connect() as c:
        if not c.execute('SELECT id FROM assets WHERE id=?',(asset_id,)).fetchone():raise ValueError('Asset not found.')
        event=c.execute('SELECT id FROM asset_events WHERE asset_id=? ORDER BY id DESC LIMIT 1',(asset_id,)).fetchone()
        c.execute('INSERT INTO asset_photos(asset_id,event_id,mime_type,photo_bytes,created_at) VALUES (?,?,?,?,?)',
                  (asset_id,event['id'] if event else None,mime_type,data,now()))


def asset_event(c, asset_id, action, before, after, remarks, actor):
    c.execute('INSERT INTO asset_events(asset_id,event_type,before_json,after_json,remarks,actor_id,created_at) VALUES (?,?,?,?,?,?,?)',
             (asset_id,action,json.dumps(before,ensure_ascii=False) if before else None,
              json.dumps(after,ensure_ascii=False),remarks,actor,now()))


def validate_location(c, loc_id):
    row=c.execute('SELECT * FROM locations WHERE id=? AND active=1',(loc_id,)).fetchone()
    if not row: raise ValueError('Please select an active location.')
    return row


def validate_category(c, cat_id):
    row=c.execute('SELECT * FROM categories WHERE id=?',(cat_id,)).fetchone()
    if not row: raise ValueError('Please select a valid category.')
    return row


def require_remark(remarks):
    value=(remarks or '').strip()
    if len(value)<5: raise ValueError('Reason / comments are required (minimum 5 characters).')
    return value[:2000]


def new_asset(fields, actor, allow_import_field_site=False):
    # Registration is intentionally minimal; movement remarks are still compulsory for transfers.
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        category_id=int(fields['category_id'])
        location_id=int(fields['location_id'])
        validate_category(c,category_id)
        validate_location(c,location_id)
        serial=fields.get('serial_number','').strip()
        if not serial: raise ValueError('Serial number is required.')
        if len(serial)>180: raise ValueError('Serial number is too long.')
        loc=c.execute('SELECT kind FROM locations WHERE id=?',(location_id,)).fetchone()
        if loc['kind'] not in ('STORE_ROOM','FIELD_ROOM') and not (allow_import_field_site and loc['kind'] in ('FIELD_SITE','ICCC')):
            raise ValueError('First-time manual registration must be in Store Room or Field Room. Field sites are permitted only for bulk onboarding of existing equipment.')
        category=c.execute('SELECT name FROM categories WHERE id=?',(category_id,)).fetchone()['name']
        condition=fields.get('condition','NOT_TESTED') or 'NOT_TESTED'
        if condition not in CONDITIONS: raise ValueError('Invalid asset condition.')
        regdate=(fields.get('registered_on') or today()).strip()
        from datetime import date as date_type
        try:date_type.fromisoformat(regdate)
        except ValueError:raise ValueError('Registration date must be YYYY-MM-DD.')
        if regdate>today():raise ValueError('Registration date cannot be in the future.')
        status='SPARE' if loc['kind'] in ('STORE_ROOM','FIELD_ROOM') else 'INSTALLED'
        stamp=now()
        cur=c.execute("""INSERT INTO assets(serial_number,asset_name,category_id,manufacturer,model,
          location_id,status,condition,registered_on,created_at,updated_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
          (serial,(fields.get('asset_name') or category).strip() or category,category_id,
           fields.get('manufacturer','').strip(),fields.get('model','').strip(),location_id,
           status,condition,regdate,stamp,stamp))
        aid=cur.lastrowid
        assigned_system=normalize_assigned_system(fields.get('assigned_system'))
        c.execute('UPDATE assets SET assigned_system=?,assigned_to=? WHERE id=?',
                  (assigned_system,(fields.get('assigned_to') or '').strip(),aid))
        c.execute('UPDATE assets SET asset_tag=? WHERE id=?',(f'DSCL-AST-{aid:06d}',aid))
        comment=(fields.get('remarks') or 'Asset registered manually / bulk inventory').strip()
        asset_event(c,aid,'REGISTER',None,asset_state(c,aid),comment,actor)
        return aid


def normalize_assigned_system(value):
    """Normalize custom system labels while keeping existing values compatible."""
    name = " ".join(str(value or "").strip().split()).upper()
    if len(name) > 80:
        raise ValueError("Assigned system must be 80 characters or fewer.")
    if any(ord(ch) < 32 for ch in name):
        raise ValueError("Assigned system contains invalid characters.")
    return name


def list_assigned_systems():
    """Offer built-in and previously used system names."""
    with db_connect() as c:
        names = [r[0] for r in c.execute(
            "SELECT DISTINCT assigned_system FROM assets "
            "WHERE assigned_system IS NOT NULL AND TRIM(assigned_system) != ''"
        )]
    return sorted(set(['ICCC', 'PCC', 'BMS'] + names))


ASSET_EDIT_FIELDS = ('asset_name','serial_number','category_id','manufacturer','model','status','condition',
                     'install_point','purchase_date','warranty_until','supplier','invoice_number','value_inr','notes')


def edit_asset(asset_id, fields, actor):
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=asset_state(c,asset_id)
        if not old:raise ValueError('Asset not found.')
        if old['status'] in ('ARCHIVED','DISCARDED'):raise ValueError('Archived or discarded assets cannot be edited.')
        category_id=int(fields.get('category_id') or old['category_id'])
        validate_category(c,category_id)
        serial=(fields.get('serial_number') or '').strip()
        if not serial:raise ValueError('Serial number is required.')
        condition=fields.get('condition') or old['condition']
        if condition not in CONDITIONS:raise ValueError('Invalid condition.')
        regdate=(fields.get('registered_on') or old.get('registered_on') or today()).strip()
        from datetime import date as date_type
        try:date_type.fromisoformat(regdate)
        except ValueError:raise ValueError('Registration date must be YYYY-MM-DD.')
        if regdate>today():raise ValueError('Registration date cannot be in the future.')
        changes={'asset_name':(fields.get('asset_name') or old['asset_name']).strip(),
                 'serial_number':serial,'category_id':category_id,
                 'manufacturer':fields.get('manufacturer','').strip(),
                 'model':fields.get('model','').strip(),
                 'condition':condition,'registered_on':regdate,
                 'assigned_system':normalize_assigned_system(fields.get('assigned_system',old.get('assigned_system',''))),
                 'assigned_to':fields.get('assigned_to',old.get('assigned_to','')).strip()}
        changed={k:v for k,v in changes.items() if v!=old[k]}
        if not changed:raise ValueError('No changes detected.')
        c.execute('UPDATE assets SET '+', '.join(f'{k}=?' for k in changed)+',updated_at=? WHERE id=?',
                  list(changed.values())+[now(),asset_id])
        asset_event(c,asset_id,'EDIT',old,asset_state(c,asset_id),
                    (fields.get('remarks') or 'Asset details corrected').strip(),actor)

def transfer_asset(asset_id, new_location, remarks, actor, install_point=None, movement_type=''):
    remark=require_remark(remarks)
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=asset_state(c,asset_id)
        if not old: raise ValueError('Asset was not found.')
        if old['status'] in ('ARCHIVED','UNDER_REPAIR') or old['status']=='DISCARDED':
            raise ValueError('This asset cannot be transferred while archived, discarded or under repair.')
        validate_location(c,int(new_location))
        dest=c.execute('SELECT kind FROM locations WHERE id=?',(int(new_location),)).fetchone()
        source=c.execute('SELECT kind FROM locations WHERE id=?',(old['location_id'],)).fetchone()
        if old['location_id']==int(new_location):raise ValueError('Destination must differ from the current location.')
        source_kind=source['kind'];dest_kind=dest['kind']
        types={
          'STORE_TO_FIELD':(source_kind=='STORE_ROOM' and dest_kind=='FIELD_ROOM'),
          'FIELD_TO_STORE':(source_kind=='FIELD_ROOM' and dest_kind=='STORE_ROOM'),
          'LOCATION_TO_LOCATION':(source_kind in ('FIELD_SITE','ICCC') and dest_kind in ('FIELD_SITE','ICCC')),
          'ROOM_TO_LOCATION':(source_kind in ('FIELD_ROOM','STORE_ROOM') and dest_kind in ('FIELD_SITE','ICCC')),
          'LOCATION_TO_ROOM':(source_kind in ('FIELD_SITE','ICCC') and dest_kind in ('FIELD_ROOM','STORE_ROOM')),
        }
        if not types.get(movement_type,False):
            raise ValueError('Movement direction does not match the actual source and selected destination.')
        site=old['install_point'] if install_point is None else install_point.strip()
        next_status='INSTALLED' if dest_kind in ('FIELD_SITE','ICCC') else 'SPARE'
        c.execute('UPDATE assets SET location_id=?,status=?,install_point=?,updated_at=? WHERE id=?',
                  (int(new_location),next_status,site,now(),asset_id))
        asset_event(c,asset_id,movement_type,old,asset_state(c,asset_id),remark,actor)


def repair_action(asset_id,action,fields,actor):
    remark=require_remark(fields.get('remarks'))
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=asset_state(c,asset_id)
        if not old or old['status']=='ARCHIVED':raise ValueError('Asset not available.')
        if action=='SEND_REPAIR':
            if old['status']=='UNDER_REPAIR' or old['status']=='DISCARDED':
                raise ValueError('Asset already under repair or discarded.')
            destination=(fields.get('repair_vendor') or '').strip()
            if len(destination)<2:raise ValueError('Repair vendor or workshop name is required.')
            repair_loc=c.execute("SELECT id FROM locations WHERE code='REPAIR'").fetchone()['id']
            c.execute('INSERT INTO asset_repairs(asset_id,sent_at,sent_by,sent_remarks,repair_destination) VALUES (?,?,?,?,?)',
                      (asset_id,now(),actor,remark,destination))
            c.execute("UPDATE assets SET status='UNDER_REPAIR',location_id=?,updated_at=? WHERE id=?",(repair_loc,now(),asset_id))
            asset_event(c,asset_id,'SENT_TO_REPAIR',old,asset_state(c,asset_id),remark+' | Vendor: '+destination,actor)
        elif action=='RETURN_REPAIR':
            if old['status']!='UNDER_REPAIR':raise ValueError('Only assets under repair can be returned.')
            repair=c.execute('SELECT * FROM asset_repairs WHERE asset_id=? AND returned_at IS NULL ORDER BY id DESC LIMIT 1',(asset_id,)).fetchone()
            if not repair:raise ValueError('No open repair record exists.')
            lid=int(fields.get('to_location_id') or 0)
            dest=c.execute('SELECT kind FROM locations WHERE id=? AND active=1',(lid,)).fetchone()
            if not dest or dest['kind'] not in ('STORE_ROOM','FIELD_ROOM'):
                raise ValueError('Repaired assets must return to Store Room or Field Room.')
            c.execute('UPDATE asset_repairs SET returned_at=?,returned_by=?,return_remarks=?,return_location_id=? WHERE id=?',
                      (now(),actor,remark,lid,repair['id']))
            c.execute("UPDATE assets SET status='SPARE',location_id=?,updated_at=? WHERE id=?",(lid,now(),asset_id))
            asset_event(c,asset_id,'RETURNED_FROM_REPAIR',old,asset_state(c,asset_id),remark,actor)
        elif action=='DISCARD':
            if old['status']=='DISCARDED':raise ValueError('Item has already been discarded.')
            if old['status']=='UNDER_REPAIR':raise ValueError('Return the item from repair before discarding.')
            disposal=c.execute("SELECT id FROM locations WHERE code='DISCARD'").fetchone()['id']
            c.execute("UPDATE assets SET status='DISCARDED',location_id=?,updated_at=? WHERE id=?",(disposal,now(),asset_id))
            asset_event(c,asset_id,'DISCARDED',old,asset_state(c,asset_id),remark,actor)
        else:raise ValueError('Unknown lifecycle movement.')


def open_repairs():
    with db_connect() as c:
        return [dict(r) for r in c.execute("""SELECT r.*,a.asset_tag,a.serial_number,a.asset_name,a.manufacturer,a.model,
          u.fullname AS sent_by_name,CAST(julianday('now','+5 hours','+30 minutes')-julianday(substr(r.sent_at,1,19)) AS INTEGER) days_open
          FROM asset_repairs r JOIN assets a ON a.id=r.asset_id JOIN users u ON u.id=r.sent_by
          WHERE r.returned_at IS NULL ORDER BY r.sent_at""")]


def archive_asset(asset_id, remarks, actor, restore=False):
    remark=require_remark(remarks)
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=asset_state(c,asset_id)
        if not old: raise ValueError('Asset was not found.')
        if restore:
            if old['status']!='ARCHIVED': raise ValueError('Only archived assets can be restored.')
            c.execute("UPDATE assets SET status='SPARE',archived_at='',updated_at=? WHERE id=?",(now(),asset_id))
            action='RESTORE'
        else:
            if old['status']=='ARCHIVED': raise ValueError('Asset is already archived.')
            if old['status']=='DISCARDED': raise ValueError('Discarded equipment must retain its disposal record.')
            c.execute("UPDATE assets SET status='ARCHIVED',archived_at=?,updated_at=? WHERE id=?",(now(),now(),asset_id))
            action='ARCHIVE'
        asset_event(c,asset_id,action,old,asset_state(c,asset_id),remark,actor)


def new_spare(fields, actor):
    remark=require_remark(fields.get('remarks'))
    name=fields.get('name','').strip()
    sku=fields.get('sku','').strip()
    if not name or not sku: raise ValueError('SKU and spare name are required.')
    minimum=int(fields.get('reorder_level') or 0)
    if minimum<0: raise ValueError('Minimum stock cannot be negative.')
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        validate_category(c,int(fields['category_id']))
        cur=c.execute('''INSERT INTO spares(sku,name,category_id,unit,manufacturer,model,reorder_level,notes,created_at,updated_at)
             VALUES(?,?,?,?,?,?,?,?,?,?)''',
             (sku,name,int(fields['category_id']),fields.get('unit','Nos').strip() or 'Nos',
              fields.get('manufacturer','').strip(),fields.get('model','').strip(),minimum,
              fields.get('notes','').strip(),now(),now()))
        audit_master(c,actor,'CREATE','SPARE',cur.lastrowid,remark)
        return cur.lastrowid


def edit_spare(spare_id,fields,actor):
    remark=require_remark(fields.get('remarks'))
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute('SELECT * FROM spares WHERE id=?',(spare_id,)).fetchone()
        if not existing: raise ValueError('Spare item does not exist.')
        if not existing['active']: raise ValueError('Archived spare masters cannot be edited.')
        validate_category(c,int(fields['category_id']))
        minimum=int(fields.get('reorder_level') or 0)
        if minimum<0: raise ValueError('Minimum stock cannot be negative.')
        sku=fields.get('sku','').strip()
        name=fields.get('name','').strip()
        if not sku or not name: raise ValueError('SKU and spare name are required.')
        c.execute('''UPDATE spares SET sku=?,name=?,category_id=?,unit=?,manufacturer=?,model=?,
                 reorder_level=?,notes=?,updated_at=? WHERE id=?''',
                  (sku,name,int(fields['category_id']),fields.get('unit','Nos').strip() or 'Nos',
                   fields.get('manufacturer','').strip(),fields.get('model','').strip(),minimum,
                   fields.get('notes','').strip(),now(),spare_id))
        audit_master(c,actor,'EDIT','SPARE',spare_id,remark)



def archive_spare(spare_id,remarks,actor,restore=False):
    remark=require_remark(remarks)
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT * FROM spares WHERE id=?',(spare_id,)).fetchone()
        if not old: raise ValueError('Spare SKU not found.')
        if restore:
            if old['active']: raise ValueError('Spare item is already active.')
            c.execute('UPDATE spares SET active=1,updated_at=? WHERE id=?',(now(),spare_id))
            action='RESTORE'
        else:
            if not old['active']: raise ValueError('Spare item is already archived.')
            held=c.execute('SELECT COALESCE(SUM(quantity),0) qty FROM spare_balances WHERE spare_id=?',(spare_id,)).fetchone()['qty']
            if held:raise ValueError('Issue, transfer, or reconcile all remaining stock to zero before archiving the spare SKU.')
            c.execute('UPDATE spares SET active=0,updated_at=? WHERE id=?',(now(),spare_id))
            action='ARCHIVE'
        audit_master(c,actor,action,'SPARE',spare_id,remark)


def _balance_delta(c,spare_id,loc_id,delta):
    c.execute('INSERT OR IGNORE INTO spare_balances(spare_id,location_id,quantity) VALUES (?,?,0)',(spare_id,loc_id))
    old=c.execute('SELECT quantity FROM spare_balances WHERE spare_id=? AND location_id=?',
                  (spare_id,loc_id)).fetchone()['quantity']
    if old+delta<0: raise ValueError(f'Insufficient stock. Available quantity: {old}.')
    c.execute('UPDATE spare_balances SET quantity=? WHERE spare_id=? AND location_id=?',
              (old+delta,spare_id,loc_id))


def stock_action(spare_id,action,fields,actor):
    remark=require_remark(fields.get('remarks'))
    quantity=int(fields.get('quantity') or 0)
    if action in ('RECEIPT','TRANSFER','ISSUE') and quantity<=0:
        raise ValueError('Quantity must be greater than zero.')
    if action=='ADJUST' and quantity==0: raise ValueError('Adjustment cannot be zero. Use a signed quantity, e.g. -2.')
    ref=fields.get('reference_number','').strip()
    stamp=now()
    tx=secrets.token_hex(9).upper()
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        spare=c.execute('SELECT * FROM spares WHERE id=? AND active=1',(spare_id,)).fetchone()
        if not spare: raise ValueError('Active spare item was not found.')
        loc=int(fields.get('location_id') or 0)
        validate_location(c,loc)
        dest=int(fields.get('to_location_id') or 0) if action=='TRANSFER' else None
        if action=='TRANSFER':
            validate_location(c,dest)
            if loc==dest: raise ValueError('Source and destination must be different.')
        def log(lid,other,change,mtype):
            c.execute('''INSERT INTO spare_movements(transfer_ref,spare_id,location_id,other_location_id,
             qty_delta,movement_type,reference_number,remarks,actor_id,created_at)
             VALUES (?,?,?,?,?,?,?,?,?,?)''',(tx,spare_id,lid,other,change,mtype,ref,remark,actor,stamp))
        if action=='RECEIPT':
            _balance_delta(c,spare_id,loc,quantity)
            log(loc,None,quantity,'RECEIPT')
        elif action=='TRANSFER':
            _balance_delta(c,spare_id,loc,-quantity)
            _balance_delta(c,spare_id,dest,quantity)
            log(loc,dest,-quantity,'TRANSFER_OUT')
            log(dest,loc,quantity,'TRANSFER_IN')
        elif action=='ISSUE':
            _balance_delta(c,spare_id,loc,-quantity)
            log(loc,None,-quantity,'ISSUE')
        elif action=='ADJUST':
            _balance_delta(c,spare_id,loc,quantity)
            log(loc,None,quantity,'ADJUSTMENT')
        else: raise ValueError('Unknown stock action.')
        return tx


def allowed_rows(table):
    if table not in ('locations','categories'): raise ValueError('Invalid master table')
    with db_connect() as c:
        return [dict(x) for x in c.execute(f'SELECT * FROM {table} ORDER BY name')]


def get_asset_counts():
    with db_connect() as c:
        result=c.execute("SELECT status,COUNT(*) n FROM assets GROUP BY status").fetchall()
        count={r['status']:r['n'] for r in result}
        total=c.execute('SELECT COUNT(*) n FROM assets').fetchone()['n']
        locs=[dict(r) for r in c.execute('''SELECT l.id,l.name,l.kind,COUNT(a.id) AS assets
             FROM locations l LEFT JOIN assets a ON a.location_id=l.id AND a.status!='ARCHIVED'
             WHERE l.active=1 GROUP BY l.id ORDER BY l.id''')]
        stock=[dict(r) for r in c.execute('''SELECT l.id,l.name,l.kind,
         COALESCE(SUM(b.quantity),0) AS total_units,
         COUNT(CASE WHEN b.quantity>0 THEN 1 END) AS distinct_skus
         FROM locations l LEFT JOIN spare_balances b ON b.location_id=l.id
         WHERE l.active=1 GROUP BY l.id ORDER BY l.id''')]
        low=[dict(r) for r in c.execute('''SELECT s.id,s.sku,s.name,s.unit,s.reorder_level,
             COALESCE(SUM(b.quantity),0) total FROM spares s
             LEFT JOIN spare_balances b ON b.spare_id=s.id WHERE s.active=1
             GROUP BY s.id HAVING total < s.reorder_level ORDER BY total ASC, s.name LIMIT 10''')]
        start=today()+'T00:00:00'
        events=c.execute('SELECT COUNT(*) n FROM asset_events WHERE created_at>=?',(start,)).fetchone()['n']
        moves=c.execute("SELECT COUNT(DISTINCT transfer_ref) n FROM spare_movements WHERE created_at>=?",(start,)).fetchone()['n']
        new=c.execute("SELECT COUNT(*) n FROM asset_events WHERE event_type='REGISTER' AND created_at>=?",(start,)).fetchone()['n']
        recent=[dict(r) for r in c.execute('''SELECT e.created_at,e.event_type,e.remarks,a.asset_tag,a.asset_name,u.fullname
             FROM asset_events e JOIN assets a ON a.id=e.asset_id JOIN users u ON u.id=e.actor_id
             ORDER BY e.id DESC LIMIT 7''')]
        replacements=c.execute('SELECT COUNT(*) n FROM replacement_cycles').fetchone()['n']
        return dict(count=count,total=total,replacement_count=replacements,locs=locs,stock=stock,low=low,events=events,
                    spare_transactions=moves,new_assets=new,recent=recent)


def get_report(day):
    """Reconstruct quantities and asset location/status using immutable movement history."""
    datetime.strptime(day,'%Y-%m-%d')
    cutoff=day+'T23:59:59.999999+05:30'
    day_start=day+'T00:00:00'
    with db_connect() as c:
        c.execute('BEGIN')  # Read one consistent SQLite snapshot for all report sections.
        # Last asset event on/before local date end describes location and status at that time.
        rows=c.execute('''SELECT e.asset_id,e.after_json,e.event_type,e.created_at
                 FROM asset_events e JOIN (
                   SELECT asset_id, MAX(id) AS max_id FROM asset_events
                   WHERE created_at<=? GROUP BY asset_id
                 ) q ON e.id=q.max_id ORDER BY e.asset_id''',(cutoff,)).fetchall()
        assets=[]
        for row in rows:
            item=json.loads(row['after_json'])
            assets.append(item)
        active=[a for a in assets if a['status']!='ARCHIVED']
        archived=len(assets)-len(active)
        statuses={s:sum(a['status']==s for a in active) for s in STATUSES[:-1]}
        loc_counts={}
        cat_counts={}
        for a in active:
            loc_counts[a['location_name']]=loc_counts.get(a['location_name'],0)+1
            cat_counts[a['category_name']]=cat_counts.get(a['category_name'],0)+1
        # Summation of movement ledger allows historical store/field-room balances.
        balances=[dict(x) for x in c.execute('''SELECT s.id AS spare_id,s.sku,s.name,s.unit,s.reorder_level,
            l.name AS location_name,l.kind,SUM(m.qty_delta) AS qty
            FROM spare_movements m JOIN spares s ON s.id=m.spare_id
            JOIN locations l ON l.id=m.location_id
            WHERE m.created_at<=? GROUP BY m.spare_id,m.location_id
            ORDER BY s.name,l.name''',(cutoff,))]
        totals={}
        for r in balances:
            k=r['spare_id']
            if k not in totals:
                totals[k]=dict(sku=r['sku'],name=r['name'],unit=r['unit'],min=r['reorder_level'],qty=0)
            totals[k]['qty']+=r['qty']
        low=[v for v in totals.values() if v['min']>v['qty']]
        master_activity=[dict(x) for x in c.execute('''SELECT ma.created_at,ma.action,ma.object_type,ma.object_id,ma.details AS remarks,
            u.fullname AS actor FROM master_audit ma JOIN users u ON u.id=ma.actor_id
            WHERE ma.created_at>=? AND ma.created_at<=? ORDER BY ma.id''',(day_start,cutoff))]
        act=[dict(x) for x in c.execute('''SELECT e.created_at,e.event_type,a.asset_tag,a.asset_name,
            e.remarks,u.fullname AS actor FROM asset_events e
            JOIN assets a ON a.id=e.asset_id JOIN users u ON u.id=e.actor_id
            WHERE e.created_at>=? AND e.created_at<=? ORDER BY e.id''',(day_start,cutoff))]
        movements=[dict(x) for x in c.execute('''SELECT m.created_at,m.transfer_ref,s.sku,s.name,
            m.movement_type,l.name AS location_name,m.qty_delta,m.reference_number,m.remarks,
            u.fullname AS actor FROM spare_movements m
            JOIN spares s ON s.id=m.spare_id JOIN locations l ON l.id=m.location_id
            JOIN users u ON u.id=m.actor_id WHERE m.created_at>=? AND m.created_at<=?
            ORDER BY m.id''',(day_start,cutoff))]
        return dict(date=day,generated_at=now(),asset_count=len(active),archived_count=archived,
           status_counts=statuses,location_counts=loc_counts,category_counts=cat_counts,
           spare_balances=balances,spare_items=list(totals.values()),low_stock=low,
           repairs_open_as_of=[dict(x) for x in c.execute('''SELECT r.asset_id,a.asset_tag,a.serial_number,a.asset_name,
              r.sent_at,r.repair_destination,r.sent_remarks FROM asset_repairs r JOIN assets a ON a.id=r.asset_id
              WHERE r.sent_at<=? AND (r.returned_at IS NULL OR r.returned_at>?) ORDER BY r.sent_at''',(cutoff,cutoff))],
           assets=active,asset_activity=act,stock_activity=movements,master_activity=master_activity,
           new_assets=sum(x['event_type']=='REGISTER' for x in act),
           asset_transfers=sum(x['event_type'] in ('TRANSFER','STORE_TO_FIELD','FIELD_TO_STORE','LOCATION_TO_LOCATION','ROOM_TO_LOCATION','LOCATION_TO_ROOM') for x in act),
           spare_receipts=sum(x['movement_type']=='RECEIPT' for x in movements),
           spare_transfer_transactions=len(set(x['transfer_ref'] for x in movements if x['movement_type'].startswith('TRANSFER'))))


def group_locations():
    with db_connect() as c:
        return [dict(x) for x in c.execute('''SELECT l.id,l.name,l.kind,l.parent_id,
            p.name AS parent_name,COUNT(a.id) AS direct_assets
            FROM locations l LEFT JOIN locations p ON p.id=l.parent_id
            LEFT JOIN assets a ON a.location_id=l.id AND a.status!='ARCHIVED'
            WHERE l.active=1 GROUP BY l.id ORDER BY COALESCE(p.name,l.name), l.parent_id IS NOT NULL,l.name''')]


def attach_location(child_id,parent_id,actor,remarks):
    reason=require_remark(remarks)
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        child=validate_location(c,int(child_id))
        parent=validate_location(c,int(parent_id)) if parent_id else None
        if parent and (child['id']==parent['id'] or parent['parent_id'] is not None):
            raise ValueError('Parent must be a top-level location and cannot be the child itself.')
        if child['kind'] in ('STORE_ROOM','FIELD_ROOM','REPAIR_CENTER','OTHER'):
            raise ValueError('Rooms and system locations cannot be grouped as child sites.')
        if c.execute('SELECT 1 FROM locations WHERE parent_id=? LIMIT 1',(child['id'],)).fetchone():
            raise ValueError('A location with sublocations cannot become a child.')
        c.execute('UPDATE locations SET parent_id=? WHERE id=?',(parent['id'] if parent else None,child['id']))
        audit_master(c,actor,'LOCATION_GROUP','LOCATION',child['id'],reason)


def replace_component(asset_id,fields,actor):
    reason=require_remark(fields.get('remarks'))
    serial=(fields.get('new_serial') or '').strip()
    if not serial or len(serial)>180:raise ValueError('New serial number is required (max 180 characters).')
    with db_connect() as c:
        c.execute('BEGIN IMMEDIATE')
        old=asset_state(c,asset_id)
        if not old or old['status']!='UNDER_REPAIR':
            raise ValueError('A component can only be replaced while its asset is under repair.')
        if serial.casefold()==(old['serial_number'] or '').casefold():
            raise ValueError('The replacement component must have a different serial number.')
        if c.execute('SELECT 1 FROM assets WHERE serial_number=? COLLATE NOCASE',(serial,)).fetchone():
            raise ValueError('This serial number is currently registered to another asset.')
        if c.execute('SELECT 1 FROM replacement_cycles WHERE new_serial=? COLLATE NOCASE',(serial,)).fetchone():
            raise ValueError('This serial number was already used in a prior replacement cycle.')
        repair=c.execute('SELECT * FROM asset_repairs WHERE asset_id=? AND returned_at IS NULL ORDER BY id DESC LIMIT 1',(asset_id,)).fetchone()
        if not repair:raise ValueError('No open repair record exists.')
        dest=int(fields.get('to_location_id') or 0)
        loc=validate_location(c,dest)
        if loc['kind'] not in ('STORE_ROOM','FIELD_ROOM','FIELD_SITE','ICCC'):
            raise ValueError('Return location must be a room or an installed field site.')
        manufacturer=(fields.get('new_manufacturer') or old['manufacturer']).strip()
        model=(fields.get('new_model') or old['model']).strip()
        condition=(fields.get('new_condition') or 'GOOD').strip()
        if condition not in CONDITIONS:raise ValueError('Invalid replacement condition.')
        c.execute('''INSERT INTO replacement_cycles(asset_id,old_serial,new_serial,old_manufacturer,
          new_manufacturer,old_model,new_model,old_condition,new_condition,repair_id,
          return_location_id,reason,actor_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (asset_id,old['serial_number'],serial,old['manufacturer'],manufacturer,
           old['model'],model,old['condition'],condition,repair['id'],dest,reason,actor,now()))
        status='SPARE' if loc['kind'] in ('STORE_ROOM','FIELD_ROOM') else 'INSTALLED'
        c.execute('''UPDATE assets SET serial_number=?,manufacturer=?,model=?,condition=?,
          location_id=?,status=?,updated_at=? WHERE id=?''',
          (serial,manufacturer,model,condition,dest,status,now(),asset_id))
        c.execute('''UPDATE asset_repairs SET returned_at=?,returned_by=?,return_remarks=?,return_location_id=?
           WHERE id=?''',(now(),actor,'Replacement: '+reason,dest,repair['id']))
        asset_event(c,asset_id,'COMPONENT_REPLACED',old,asset_state(c,asset_id),reason,actor)
        return asset_id


def replacement_history(asset_id=None):
    with db_connect() as c:
        sql='''SELECT r.*,a.asset_tag,a.asset_name,l.name AS return_location,u.fullname
          FROM replacement_cycles r JOIN assets a ON a.id=r.asset_id
          JOIN locations l ON l.id=r.return_location_id
          JOIN users u ON u.id=r.actor_id'''
        if asset_id is not None:return [dict(r) for r in c.execute(sql+' WHERE r.asset_id=? ORDER BY r.id DESC',(asset_id,))]
        return [dict(r) for r in c.execute(sql+' ORDER BY r.id DESC LIMIT 1000')]

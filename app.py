"""Davangere Smart City Asset Management System.

Run: python app.py init-admin      (first time)
     python app.py                 (local application)
     python app.py end-of-day      (save the current day's report)
Python 3.12+; no third-party dependencies.
"""
import csv
import getpass
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import db
import ui

ROOT=Path(__file__).resolve().parent
REPORT_DIR=ROOT/'reports'
ASSET_IMPORT_COLUMNS=['asset_name','serial_number','category','location','status','condition',
  'manufacturer','model','install_point','purchase_date','warranty_until','supplier','invoice_number','value_inr','notes','remarks']
FAILED_LOGINS={}
MAX_BODY=12*1024*1024
MAX_PHOTO=3*1024*1024


def snapshot_path(day):
    return REPORT_DIR/f'daily_{day}.json'


def save_snapshot(day,overwrite=False):
    """Persist a frozen end-of-day report, computed as of the day, even if job executes next morning."""
    date.fromisoformat(day)
    if day>db.today(): raise ValueError('Cannot freeze a future date.')
    REPORT_DIR.mkdir(exist_ok=True)
    destination=snapshot_path(day)
    if destination.exists() and not overwrite: return destination
    report=db.get_report(day)
    report['snapshot_created_at']=db.now()
    raw=json.dumps(report,indent=2,ensure_ascii=False)
    temporary=destination.with_name(destination.name+'.tmp-'+secrets.token_hex(4))
    temporary.write_text(raw,encoding='utf-8')
    os.replace(temporary,destination)
    return destination


def report_for(day):
    if day<db.today() and snapshot_path(day).exists():
        return json.loads(snapshot_path(day).read_text(encoding='utf8')),True
    result=db.get_report(day)
    return result,False


def scheduler_loop(stop):
    """Close yesterday's books after midnight while the application is running.
       Every startup also backfills yesterday in case service was stopped.
    """
    while not stop.is_set():
        try:
            yesterday=(date.fromisoformat(db.today())-timedelta(days=1)).isoformat()
            save_snapshot(yesterday)
        except Exception as exc:
            print('EOD snapshot warning:',exc,file=sys.stderr)
        stop.wait(60)


def csv_bytes(rows,headings):
    out=io.StringIO(newline='')
    wr=csv.writer(out)
    wr.writerow(headings)
    for row in rows:
        clean=[]
        for col in row:
            val='' if col is None else str(col)
            # Suppress spreadsheet formula injection on CSV opening in Excel.
            if val and val.lstrip(' \t').startswith(('=','+','-','@')):
                val="'"+val
            clean.append(val)
        wr.writerow(clean)
    return out.getvalue().encode('utf-8-sig')


def validated_photo(files):
    if not files.get('photo'):return None
    filename,data=files['photo']
    if len(data)>MAX_PHOTO:raise ValueError('Photo must not exceed 3 MB.')
    if not data:return None
    if data.startswith(b'\xff\xd8\xff'):kind='image/jpeg'
    elif data.startswith(b'\x89PNG\r\n\x1a\n'):kind='image/png'
    elif len(data)>12 and data[:4]==b'RIFF' and data[8:12]==b'WEBP':kind='image/webp'
    else:raise ValueError('Only real JPG, PNG or WebP image files are accepted.')
    return data,kind


def optional_int(val):
    try:return int(val)
    except (ValueError,TypeError):return 0


def query_one(c,sql,args=()):
    row=c.execute(sql,args).fetchone()
    return dict(row) if row else None


def home_data():
    data=db.get_asset_counts()
    data['repairs_open']=db.open_repairs()
    return data


class Handler(BaseHTTPRequestHandler):
    server_version='DSCAM/1.0'
    def log_message(self,format,*args):
        print('%s - %s' % (self.address_string(),format%args))

    def url_parts(self):
        parsed=urlsplit(self.path)
        path=parsed.path.rstrip('/') or '/'
        args={k:v[0] for k,v in parse_qs(parsed.query,keep_blank_values=True).items()}
        return path,args

    def current_user(self):
        if hasattr(self,'_current_user'):return self._current_user
        cookie=SimpleCookie()
        try:cookie.load(self.headers.get('Cookie',''))
        except Exception:pass
        sid=cookie.get('dascam_session')
        self._session=sid.value if sid else ''
        self._current_user=db.session_user(self._session)
        return self._current_user

    def send_output(self,body,status=200,content_type='text/html; charset=utf-8',headers=None):
        if isinstance(body,str): body=body.encode('utf8')
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store, max-age=0')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers()
        if self.command!='HEAD': self.wfile.write(body)

    def html(self,title,body,user=None,status=200,notice='',error='',active=''):
        self.send_output(ui.layout(title,body,user,notice=notice,error=error,active=active),status)

    def redirect(self,to,cookie=None):
        extra={}
        if cookie is not None:
            secure='; Secure' if os.environ.get('DASCAM_HTTPS','0')=='1' else ''
            extra['Set-Cookie']=f'dascam_session={cookie}; HttpOnly; SameSite=Lax; Path=/{secure}' if cookie else f'dascam_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0{secure}'
        self.send_output(b'',303,headers={'Location':to,**extra})

    def goto(self,path,msg='',err=''):
        qs=urlencode({'msg':msg} if msg else {'err':err}) if (msg or err) else ''
        self.redirect(path+('?' + qs if qs else ''))

    def error_view(self,message,status=400):
        user=self.current_user()
        body=(ui.header('Request could not be completed','Please review the information and retry.')+
            '<section class="panel"><div class="alert danger">'+ui.h(message)+'</div><p>Use your browser Back button to correct the form, or return to the dashboard.</p><a href="/" class="btn secondary">Dashboard</a></section>')
        self.html('Request error',body,user,status,error='',active='')

    def require_login(self):
        user=self.current_user()
        if not user:
            self.redirect('/login')
        return user

    def require_manager(self,user):
        if user['role'] not in ('admin','manager'):raise PermissionError('Only an Asset Manager or Administrator may change inventory.')

    def require_admin(self,user):
        if user['role']!='admin':raise PermissionError('Only a System Administrator may manage user accounts.')

    def csrf_ok(self,user,form):
        return hmac.compare_digest(str(form.get('csrf','')),user['csrf_token'])

    def read_post(self):
        try:n=int(self.headers.get('Content-Length','0'))
        except ValueError:raise ValueError('Invalid POST length.')
        if n<=0 or n>MAX_BODY:raise ValueError('Request too large or empty (max 5 MB).')
        raw=self.rfile.read(n)
        kind=self.headers.get('Content-Type','').split(';',1)[0].lower()
        if kind=='application/x-www-form-urlencoded':
            form={k:v[0] for k,v in parse_qs(raw.decode('utf8'),keep_blank_values=True).items()}
            return form,{}
        if kind=='multipart/form-data':
            payload=b'Content-Type: '+self.headers['Content-Type'].encode('ascii')+b'\r\nMIME-Version: 1.0\r\n\r\n'+raw
            message=BytesParser(policy=policy.default).parsebytes(payload)
            fields={}; files={}
            for part in message.iter_parts():
                name=part.get_param('name',header='content-disposition')
                if not name: continue
                data=part.get_payload(decode=True) or b''
                if part.get_filename():files[name]=(part.get_filename(),data)
                else:fields[name]=data.decode('utf8')
            return fields,files
        raise ValueError('Unsupported form content type.')

    def serve_static(self,path):
        names={'/static/style.css':('style.css','text/css; charset=utf-8'),
               '/static/app.js':('app.js','text/javascript; charset=utf-8'),
               '/static/primary_logo.png':('primary_logo.png','image/png'),
               '/static/smart_city_logo.png':('smart_city_logo.png','image/png')}
        if path not in names:raise FileNotFoundError
        filename,ctype=names[path]
        data=(ROOT/'static'/filename).read_bytes()
        self.send_output(data,200,ctype)

    def do_GET(self):
        try:
            path,args=self.url_parts()
            if path.startswith('/static/'):
                return self.serve_static(path)
            if path=='/health':return self.send_output('ok',content_type='text/plain; charset=utf-8')
            m=re.fullmatch(r'/photos/(\d+)',path)
            if m:
                if not self.current_user():return self.redirect('/login')
                with db.db_connect() as c:
                    photo=c.execute('SELECT mime_type,photo_bytes FROM asset_photos WHERE id=?',(int(m.group(1)),)).fetchone()
                if not photo:raise FileNotFoundError('Photo not found.')
                return self.send_output(photo['photo_bytes'],content_type=photo['mime_type'])
            user=self.current_user()
            if path=='/login':
                if user:return self.redirect('/')
                return self.html('Sign In',ui.login_page(),None)
            if not user:return self.redirect('/login')
            manager=user['role'] in ('admin','manager')
            notice=args.get('msg',''); error=args.get('err','')
            if path=='/':
                return self.html('Dashboard',ui.dashboard(home_data(),manager),user,notice=notice,error=error,active='dashboard')
            if path=='/assets':
                terms=[]; values=[]
                if args.get('status_group')=='active':
                    terms.append("a.status NOT IN ('ARCHIVED','DISCARDED')")
                elif args.get('status_group')=='faulty_repair':
                    terms.append("a.status IN ('FAULTY','UNDER_REPAIR')")
                if args.get('registered_today')=='1':
                    terms.append("substr(a.created_at,1,10)=?")
                    values.append(db.today())
                if args.get('search'):
                    terms.append('(a.asset_tag LIKE ? OR a.serial_number LIKE ? OR a.asset_name LIKE ? OR a.model LIKE ? OR a.manufacturer LIKE ?)')
                    values+=['%'+args['search']+'%']*5
                if args.get('status') in db.STATUSES:
                    terms.append('a.status=?');values.append(args['status'])
                if args.get('location_group_id','').isdigit():
                    terms.append('a.location_id IN (SELECT id FROM locations WHERE id=? OR parent_id=?)')
                    values.extend([int(args['location_group_id'])]*2)
                if args.get('assigned_system'):
                    terms.append('a.assigned_system=?')
                    values.append(db.normalize_assigned_system(args['assigned_system']))
                if args.get('assigned_to'):
                    terms.append('a.assigned_to LIKE ?')
                    values.append('%'+args['assigned_to'].strip()+'%')
                if args.get('location_id') and args['location_id'].isdigit():
                    terms.append('a.location_id=?');values.append(int(args['location_id']))
                where=' WHERE '+' AND '.join(terms) if terms else ''
                with db.db_connect() as c:
                    rows=[dict(r) for r in c.execute('''SELECT a.*,l.name AS location_name,cat.name AS category_name FROM assets a
                      JOIN locations l ON l.id=a.location_id JOIN categories cat ON cat.id=a.category_id'''+where+' ORDER BY a.id DESC LIMIT 5000',values)]
                with db.db_connect() as c:
                    moves=[dict(r) for r in c.execute('''SELECT e.created_at,e.event_type,e.remarks,a.asset_tag,a.serial_number,
                      a.asset_name,u.fullname,e.before_json,e.after_json,
                      (SELECT MAX(p.id) FROM asset_photos p WHERE p.event_id=e.id) AS photo_id FROM asset_events e
                      JOIN assets a ON a.id=e.asset_id JOIN users u ON u.id=e.actor_id ORDER BY e.id DESC LIMIT 100''')]
                return self.html('Asset Register',ui.assets_list(rows,args,db.allowed_rows('categories'),db.allowed_rows('locations'),manager,db.list_assigned_systems())+ui.asset_movement_log(moves),user,notice=notice,error=error,active='assets')
            if path=='/assets/import':
                self.require_manager(user)
                return self.html('Bulk Import Assets',self.import_view(user),user,active='assets')
            if path=='/assets/import-template.xlsx':
                self.require_manager(user)
                return self.send_output((ROOT/'ASSET_BULK_IMPORT_TEMPLATE.xlsx').read_bytes(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=DSCL_Asset_Bulk_Import.xlsx'})
            if path=='/assets/new':
                self.require_manager(user)
                return self.html('Register Asset',ui.asset_form(None,db.allowed_rows('categories'),[x for x in db.allowed_rows('locations') if x['active'] and x['kind'] in ('STORE_ROOM','FIELD_ROOM')],user,db.list_assigned_systems()),user,active='assets')
            m=re.fullmatch(r'/assets/(\d+)(?:/(edit|transfer|repair|return-repair|discard|replace))?',path)
            if m:
                asset_id=int(m.group(1)); action=m.group(2)
                with db.db_connect() as c:
                    item=db.asset_state(c,asset_id)
                    if not item: raise FileNotFoundError('Asset not found.')
                    events=[dict(r) for r in c.execute('''SELECT e.*,u.fullname,
                       (SELECT MAX(p.id) FROM asset_photos p WHERE p.event_id=e.id) AS photo_id FROM asset_events e
                       JOIN users u ON u.id=e.actor_id WHERE e.asset_id=? ORDER BY e.id DESC''',(asset_id,))]
                    for e in events:
                        b=json.loads(e['before_json']) if e['before_json'] else {}
                        a=json.loads(e['after_json'])
                        e['from_location']=b.get('location_name','')
                        e['to_location']=a.get('location_name','')
                if action:
                    self.require_manager(user)
                    if item['status'] in ('ARCHIVED','DISCARDED'):raise ValueError('This asset is archived or discarded and cannot be modified.')
                    if action=='edit':return self.html('Edit Asset',ui.asset_form(item,db.allowed_rows('categories'),db.allowed_rows('locations'),user,db.list_assigned_systems()),user,active='assets')
                    if action=='transfer':return self.html('Transfer Asset',ui.asset_transfer(item,[x for x in db.allowed_rows('locations') if x['active']],user),user,active='assets')
                    if action=='replace':return self.html('Replace Component',ui.replacement_form(item,db.allowed_rows('locations'),user,db.list_assigned_systems()),user,active='assets')
                    return self.html('Asset Lifecycle',ui.lifecycle_form(item,action,[x for x in db.allowed_rows('locations') if x['active']],user),user,active='assets')
                return self.html('Asset Details',ui.asset_detail(item,events,manager,user['role']=='admin',user)+ui.replacement_table(db.replacement_history(asset_id)),user,notice=notice,error=error,active='assets')
            if path=='/repairs':
                return self.html('Repair Tracking',ui.repair_page(db.open_repairs(),manager),user,active='repairs')
            if path=='/spares':
                with db.db_connect() as c:
                    rows=[dict(r) for r in c.execute('''SELECT a.*,l.name AS location_name,c.name AS category_name
                      FROM assets a JOIN locations l ON l.id=a.location_id JOIN categories c ON c.id=a.category_id
                      WHERE l.kind IN ('STORE_ROOM','FIELD_ROOM') AND a.status!='ARCHIVED' ORDER BY a.id DESC''')]
                return self.html('Spares & Stock',ui.serialized_stock_page(rows,manager),user,notice=notice,error=error,active='spares')
            if path=='/legacy-spares':
                with db.db_connect() as c:
                    rows=[dict(r) for r in c.execute('''SELECT s.*,cat.name AS category_name,
                       COALESCE(SUM(CASE WHEN l.kind='STORE_ROOM' THEN b.quantity ELSE 0 END),0) store_qty,
                       COALESCE(SUM(CASE WHEN l.kind='FIELD_ROOM' THEN b.quantity ELSE 0 END),0) field_qty,
                       COALESCE(SUM(b.quantity),0) total
                       FROM spares s JOIN categories cat ON cat.id=s.category_id
                       LEFT JOIN spare_balances b ON b.spare_id=s.id
                       LEFT JOIN locations l ON l.id=b.location_id
                       WHERE s.active=1 GROUP BY s.id ORDER BY s.name''')]
                return self.html('Spare Inventory',ui.spare_list(rows,manager),user,notice=notice,error=error,active='spares')
            if path=='/spares/new':
                self.require_manager(user)
                return self.html('Create Spare',ui.spare_form(None,db.allowed_rows('categories'),user),user,active='spares')
            m=re.fullmatch(r'/spares/(\d+)(?:/(edit|receipt|transfer|issue|adjust))?',path)
            if m:
                spare_id=int(m.group(1));action=m.group(2)
                with db.db_connect() as c:
                    item=query_one(c,'SELECT s.*,ca.name AS category_name FROM spares s JOIN categories ca ON ca.id=s.category_id WHERE s.id=?',(spare_id,))
                    if not item:raise FileNotFoundError('Spare SKU not found.')
                    balances=[dict(r) for r in c.execute('''SELECT b.location_id,b.quantity,l.name,l.kind FROM spare_balances b
                      JOIN locations l ON l.id=b.location_id WHERE b.spare_id=? ORDER BY l.id''',(spare_id,))]
                    master_events=[dict(x) for x in c.execute('''SELECT ma.*,u.fullname FROM master_audit ma
                      JOIN users u ON u.id=ma.actor_id WHERE ma.object_type='SPARE' AND ma.object_id=?
                      ORDER BY ma.id DESC''',(spare_id,))]
                    movements=[dict(r) for r in c.execute('''SELECT m.*,l.name AS location_name,u.fullname
                     FROM spare_movements m JOIN locations l ON l.id=m.location_id
                     JOIN users u ON u.id=m.actor_id WHERE m.spare_id=? ORDER BY m.id DESC LIMIT 1000''',(spare_id,))]
                if action:
                    self.require_manager(user)
                    if action=='edit':return self.html('Edit Spare',ui.spare_form(item,db.allowed_rows('categories'),user),user,active='spares')
                    return self.html('Stock Action',ui.stock_form(item,action,[x for x in db.allowed_rows('locations') if x['active']],balances,user),user,active='spares')
                return self.html('Spare Details',ui.spare_detail(item,balances,movements,master_events,manager,user['role']=='admin',user),user,notice=notice,error=error,active='spares')
            if path=='/locations/groups':
                return self.html('Grouped Locations',ui.location_groups_page(db.group_locations(),manager,user),user,active='location-groups')
            if path=='/replacements':
                return self.html('Replacement Cycles',ui.header('Component Replacement History','One asset tag, multiple physical component cycles')+ui.replacement_table(db.replacement_history()),user,active='repairs')
            if path=='/locations':
                return self.html('Locations',ui.locations_page(db.allowed_rows('locations'),user,manager),user,notice=notice,error=error,active='locations')
            if path=='/categories':
                return self.html('Categories',ui.categories_page(db.allowed_rows('categories'),user,manager),user,notice=notice,error=error,active='categories')
            if path=='/users':
                self.require_admin(user)
                with db.db_connect() as c:users=[dict(x) for x in c.execute('SELECT id,username,fullname,role,active,created_at FROM users ORDER BY id')]
                return self.html('Users',ui.users_page(users,user),user,notice=notice,error=error,active='users')
            if path=='/activity':
                with db.db_connect() as c:
                    assets=[dict(x) for x in c.execute('''SELECT e.*,a.asset_tag,u.fullname,(SELECT MAX(p.id) FROM asset_photos p WHERE p.event_id=e.id) AS photo_id FROM asset_events e JOIN assets a ON a.id=e.asset_id
                        JOIN users u ON u.id=e.actor_id '''+('WHERE substr(e.created_at,1,10)=? ' if args.get('date')=='today' else '')+'ORDER BY e.id DESC LIMIT 500', ([db.today()] if args.get('date')=='today' else []))]
                    stocks=[dict(x) for x in c.execute('''SELECT m.*,s.sku,l.name AS location_name,u.fullname FROM spare_movements m
                        JOIN spares s ON s.id=m.spare_id JOIN locations l ON l.id=m.location_id
                        JOIN users u ON u.id=m.actor_id '''+('WHERE substr(m.created_at,1,10)=? ' if args.get('date')=='today' else '')+'ORDER BY m.id DESC LIMIT 500', ([db.today()] if args.get('date')=='today' else []))]
                lookup=args.get('serial','').strip()
                found=[]
                if lookup:
                    with db.db_connect() as c:
                        found=[dict(r) for r in c.execute('''SELECT a.id,a.asset_tag,a.serial_number,a.asset_name,a.status,l.name AS location_name
                          FROM assets a JOIN locations l ON l.id=a.location_id WHERE a.serial_number=? COLLATE NOCASE OR a.asset_tag=? COLLATE NOCASE LIMIT 5''',(lookup,lookup))]
                return self.html('Movement History',ui.serial_lookup(lookup,found,manager)+ui.activity_page(assets,stocks),user,active='activity')
            if path.startswith('/reports/daily'):
                day=args.get('date',db.today())
                try:date.fromisoformat(day)
                except ValueError:raise ValueError('Please choose a valid report date.')
                if day>db.today():raise ValueError('Daily report cannot be in the future.')
                report,frozen=report_for(day)
                if path=='/reports/daily':
                    return self.html('Daily EOD Report',ui.daily_report(report,day,frozen),user,active='reports')
                if path=='/reports/daily.json':
                    return self.send_output(json.dumps(report,indent=2,ensure_ascii=False).encode('utf8'),content_type='application/json; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="dascam_eod_{day}.json"'})
                if path=='/reports/daily.csv':
                    heading=['Date/time IST','Kind','ID / SKU','Event','Location','Quantity Change','Reason / Comments','Performed By']
                    rows=[]
                    rows += [(a['created_at'],'ASSET',a['asset_tag'],a['event_type'],'','',a['remarks'],a['actor']) for a in report['asset_activity']]
                    rows += [(s['created_at'],'SPARE',s['sku'],s['movement_type'],s['location_name'],s['qty_delta'],s['remarks'],s['actor']) for s in report['stock_activity']]
                    rows += [(m['created_at'],'MASTER',str(m['object_id']),m['object_type']+' '+m['action'],'','',m['remarks'],m['actor']) for m in report.get('master_activity',[])]
                    rows.sort(key=lambda x:x[0])
                    return self.send_output(csv_bytes(rows,heading),content_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="dascam_daily_activity_{day}.csv"'})
            if path=='/export/room-stock.csv':
                with db.db_connect() as c:
                    rows=c.execute("""SELECT a.asset_tag,a.serial_number,a.asset_name,c.name,l.name,a.manufacturer,a.model,a.status,
                       a.condition,a.created_at FROM assets a JOIN categories c ON c.id=a.category_id
                       JOIN locations l ON l.id=a.location_id WHERE l.kind IN ('STORE_ROOM','FIELD_ROOM')
                       AND a.status!='ARCHIVED' ORDER BY a.id""").fetchall()
                return self.send_output(csv_bytes(rows,['Asset Tag','Serial Number','Item','Category','Room','Manufacturer','Model','Status','Condition','Registered IST']),
                  content_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="davangere_serialized_room_stock.csv"'})
            if path=='/export/assets.csv':
                with db.db_connect() as c:
                    rows=c.execute('''SELECT a.asset_tag,a.serial_number,a.asset_name,cat.name,l.name,a.status,a.condition,
                      a.manufacturer,a.model,a.install_point,a.purchase_date,a.warranty_until,a.supplier,a.invoice_number,
                      a.value_inr,a.notes,a.created_at,a.updated_at,a.registered_on FROM assets a
                      JOIN categories cat ON cat.id=a.category_id JOIN locations l ON l.id=a.location_id ORDER BY a.id''').fetchall()
                return self.send_output(csv_bytes(rows,['Asset Tag','OEM Serial','Name','Category','Location','Status','Condition','Manufacturer','Model','Installation Point','Purchased','Warranty','Vendor','Invoice','Value INR','Notes','Created IST','Updated IST','Registered Date']),
                     content_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="davangere_assets.csv"'})
            if path=='/export/spares.csv':
                with db.db_connect() as c:
                    rows=c.execute('''SELECT s.sku,s.name,cat.name,l.name,COALESCE(b.quantity,0),s.unit,s.reorder_level,s.manufacturer,s.model
                        FROM spares s JOIN categories cat ON cat.id=s.category_id CROSS JOIN locations l
                        LEFT JOIN spare_balances b ON b.spare_id=s.id AND b.location_id=l.id
                        WHERE l.active=1 ORDER BY s.sku,l.name''').fetchall()
                return self.send_output(csv_bytes(rows,['SKU','Name','Category','Location','Quantity','Unit','Reorder Level','Manufacturer','Model']),
                     content_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="davangere_spare_stock.csv"'})
            raise FileNotFoundError('Page not found.')
        except PermissionError as exc:self.error_view(str(exc),403)
        except FileNotFoundError as exc:self.error_view(str(exc) or 'Not found.',404)
        except (ValueError,sqlite3.IntegrityError) as exc:self.error_view(str(exc),400)
        except Exception as exc:
            print('GET ERROR:',repr(exc),file=sys.stderr)
            self.error_view('An unexpected server error occurred. Contact the administrator.',500)

    def import_view(self,user):
        categories=db.allowed_rows('categories');locations=db.allowed_rows('locations')
        return ui.header('Bulk Excel Asset Upload','Existing field sites supported; missing details use Different for later review.',
              '<a class="btn secondary" href="/assets/import-template.xlsx">Download Excel Template</a>')+f'''<section class="panel editor"><p><b>Only required value:</b> serial_number. Blank category, location, title, manufacturer and model become <b>Different</b> (review and correct later). Blank date defaults to today, and blank condition to Not Tested. <b>Optional columns:</b> category, location, manufacturer, model, registered_on, condition, asset_name (title). Enter a real field site where known, or use Store Room / Field Room. Common defaults below override blank category, location or manufacturer; existing serials are skipped.</p>
              <form method="post" action="/assets/import" enctype="multipart/form-data">{ui.csrf(user)}
              <label class="form-field"><span>Excel (.xlsx) or CSV file *</span><input type="file" name="file" accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" required></label>
              <div class="form-grid">{ui.named_select('Default category','default_category_id',[(0,'Use category from Excel')]+[(x['id'],x['name']) for x in categories],0)}
              {ui.field('Default manufacturer','default_manufacturer')}
              {ui.named_select('Default location','default_location_id',[(0,'Use location from Excel')]+[(x['id'],x['name']) for x in locations if x['kind'] in ('STORE_ROOM','FIELD_ROOM','FIELD_SITE','ICCC')],0)}
              </div><div class="form-actions">{ui.button('Import Assets')}</div></form>
              <div class="note">For new room-received equipment, use Asset Register → Transfer with remarks when it is deployed. Existing on-site equipment can be bulk onboarded at its verified location. Excel import is capped at 5,000 rows, 10 MB; row errors are reported after import.</div></section>'''

    def do_POST(self):
        try:
            path,args=self.url_parts()
            form,files=self.read_post()
            if path=='/login':
                ip=self.client_address[0]
                recent=[t for t in FAILED_LOGINS.get(ip,[]) if db.time.time()-t<900]
                FAILED_LOGINS[ip]=recent
                if len(recent)>=10:return self.html('Sign In',ui.login_page('Too many unsuccessful logins. Retry after 15 minutes.'),None,429)
                username=form.get('username','').strip()
                with db.db_connect() as c:row=query_one(c,'SELECT * FROM users WHERE username=? COLLATE NOCASE AND active=1',(username,))
                if not row or not db.password_ok(form.get('password',''),row['password_hash']):
                    FAILED_LOGINS[ip].append(db.time.time())
                    return self.html('Sign In',ui.login_page('Invalid username or password.'),None,401)
                FAILED_LOGINS[ip]=[]
                token=db.new_session(row['id'])
                return self.redirect('/',cookie=token)
            user=self.require_login()
            if not user:return
            if not self.csrf_ok(user,form):raise PermissionError('Your form session is invalid. Refresh the page and try again.')
            if path=='/logout':
                db.remove_session(self._session)
                return self.redirect('/login',cookie='')
            self.require_manager(user)
            if path=='/assets/import':
                from bulk_import import parse_upload,import_assets
                if 'file' not in files:raise ValueError('Choose an Excel or CSV file.')
                filename,payload=files['file']
                rows=parse_upload(filename,payload)
                result=import_assets(rows,form,user['id'])
                errors='; '.join(f"Excel row {n}: {why}" for n,why in result['errors'][:20])
                if result['errors']:
                    body=ui.header('Bulk Import Results','Imported records are saved; fix the listed rows and re-upload. Duplicate serials are skipped.')+f'<section class="panel"><h2>Imported: {result["created"]} • Skipped duplicates: {result["duplicates"]} • Invalid: {len(result["errors"])}</h2><p>{ui.h(errors)}</p><a class="btn primary" href="/assets/import">Import corrected rows</a> <a class="btn secondary" href="/assets">View register</a></section>'
                    return self.html('Import results',body,user,active='assets')
                return self.goto('/assets',f'Imported {result["created"]} assets; skipped {result["duplicates"]} existing serial numbers.')
            if path=='/assets/new':
                photo=validated_photo(files)
                aid=db.new_asset(form,user['id'])
                if photo:db.save_asset_photo(aid,*photo)
                return self.goto(f'/assets/{aid}','Asset registered successfully.')
            m=re.fullmatch(r'/assets/(\d+)/(edit|transfer|repair|return-repair|discard|replace|archive|restore)',path)
            if m:
                asset_id=int(m.group(1));action=m.group(2)
                photo=validated_photo(files)
                if action=='discard' and photo is None:raise ValueError('A photo is mandatory when discarding an asset.')
                if action=='edit':db.edit_asset(asset_id,form,user['id']);msg='Asset edits saved with comments.'
                elif action=='replace':db.replace_component(asset_id,form,user['id']);msg='Replacement cycle recorded. Asset tag and total count remain unchanged.'
                elif action=='transfer':db.transfer_asset(asset_id,int(form.get('to_location_id') or 0),form.get('remarks'),user['id'],form.get('install_point'),form.get('movement_type'));msg='Asset transfer recorded with full history.'
                elif action in ('repair','return-repair','discard'):
                    db.repair_action(asset_id,{'repair':'SEND_REPAIR','return-repair':'RETURN_REPAIR','discard':'DISCARD'}[action],form,user['id']);msg='Asset movement recorded with history.'
                elif action=='archive':db.archive_asset(asset_id,form.get('remarks'),user['id']);msg='Asset archived (audit record preserved).'
                else:
                    self.require_admin(user)
                    db.archive_asset(asset_id,form.get('remarks'),user['id'],restore=True);msg='Asset restored to SPARE status.'
                if photo:db.save_asset_photo(asset_id,*photo)
                return self.goto(f'/assets/{asset_id}',msg)
            if path=='/spares/new':
                sid=db.new_spare(form,user['id'])
                return self.goto(f'/spares/{sid}','Spare SKU created. Receive incoming stock to add quantities.')
            m=re.fullmatch(r'/spares/(\d+)/(edit|receipt|transfer|issue|adjust|archive|restore)',path)
            if m:
                sid=int(m.group(1));action=m.group(2)
                if action=='edit':
                    db.edit_spare(sid,form,user['id']);msg='Spare master updated.'
                elif action in ('archive','restore'):
                    if action=='restore':self.require_admin(user)
                    db.archive_spare(sid,form.get('remarks'),user['id'],restore=(action=='restore'))
                    msg='Spare SKU archived.' if action=='archive' else 'Spare SKU restored.'
                else:
                    ref=db.stock_action(sid,action.upper() if action!='adjust' else 'ADJUST',form,user['id'])
                    msg=f'Stock movement saved. Reference: {ref}'
                return self.goto(f'/spares/{sid}',msg)
            if path=='/locations/group':
                db.attach_location(int(form.get('child_id') or 0),int(form.get('parent_id') or 0),user['id'],form.get('remarks'))
                return self.goto('/locations/groups','Sublocation grouped under selected parent site.')
            if path=='/locations/new':
                remarks=db.require_remark(form.get('remarks'))
                kind=form.get('kind','')
                code=form.get('code','').strip()
                name=form.get('name','').strip()
                if kind not in db.KINDS:raise ValueError('Invalid location type.')
                if not name or not code:raise ValueError('Location name and code are required.')
                with db.db_connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    cur=c.execute('INSERT INTO locations(code,name,kind,address,created_at) VALUES (?,?,?,?,?)',
                        (code,name,kind,form.get('address','').strip(),db.now()))
                    db.audit_master(c,user['id'],'CREATE','LOCATION',cur.lastrowid,remarks)
                return self.goto('/locations','Location created.')
            if path=='/categories/new':
                remarks=db.require_remark(form.get('remarks'))
                name=form.get('name','').strip();domain=form.get('domain','').strip().upper()
                if not name or not domain:raise ValueError('Category name and domain required.')
                with db.db_connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    cur=c.execute('INSERT INTO categories(name,domain,created_at) VALUES (?,?,?)',(name,domain,db.now()))
                    db.audit_master(c,user['id'],'CREATE','CATEGORY',cur.lastrowid,remarks)
                return self.goto('/categories','Category added.')
            if path=='/users/new':
                self.require_admin(user)
                remarks=db.require_remark(form.get('remarks'))
                role=form.get('role','')
                if role not in ('admin','manager','viewer'):raise ValueError('Invalid user role.')
                username=form.get('username','').strip();fullname=form.get('fullname','').strip()
                if len(form.get('password',''))<10 or not username or not fullname:raise ValueError('Username, fullname and password of at least 10 characters required.')
                with db.db_connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    cur=c.execute('INSERT INTO users(username,fullname,password_hash,role,created_at) VALUES (?,?,?,?,?)',
                        (username,fullname,db.password_make(form['password']),role,db.now()))
                    db.audit_master(c,user['id'],'CREATE','USER',cur.lastrowid,remarks)
                return self.goto('/users','New staff account created.')
            raise FileNotFoundError('Action not found.')
        except PermissionError as exc:self.error_view(str(exc),403)
        except FileNotFoundError as exc:self.error_view(str(exc),404)
        except (ValueError,sqlite3.IntegrityError,KeyError) as exc:
            error=str(exc)
            if 'UNIQUE constraint failed: assets.serial_number' in error:error='That manufacturer serial number already exists in the Asset Register.'
            self.error_view(error,400)
        except Exception as exc:
            print('POST ERROR:',repr(exc),file=sys.stderr)
            self.error_view('An unexpected server error occurred. Contact the system administrator.',500)


def main():
    db.init_db()
    cmd=sys.argv[1] if len(sys.argv)>1 else 'serve'
    if cmd=='init-admin':
        print('First-time setup: create the administrator account. No default password is supplied.')
        username=input('Administrator username [admin]: ').strip() or 'admin'
        fullname=input('Administrator full name [System Administrator]: ').strip() or 'System Administrator'
        pw=getpass.getpass('Password (minimum 10 characters): ')
        confirm=getpass.getpass('Confirm password: ')
        if pw!=confirm:raise SystemExit('Passwords did not match.')
        try:db.create_admin(username,fullname,pw)
        except (ValueError,sqlite3.IntegrityError) as exc:raise SystemExit(str(exc))
        print('Administrator created successfully. Add assets manually using Spares & Stock or Asset Register.')
        return
    if cmd in ('end-of-day','end-of-day-yesterday'):
        day=(date.fromisoformat(db.today())-timedelta(days=1)).isoformat() if cmd=='end-of-day-yesterday' else (sys.argv[2] if len(sys.argv)>2 else db.today())
        try:output=save_snapshot(day,overwrite=True)
        except Exception as exc:raise SystemExit(str(exc))
        print('End-of-day snapshot saved:',output)
        return
    if cmd=='backup':
        target=ROOT/'backups'
        target.mkdir(parents=True,exist_ok=True)
        backupfile=target/('assets_backup_'+db.now().replace(':','-').replace('+','_')+'.sqlite3')
        with db.db_connect() as source, sqlite3.connect(str(backupfile)) as destination:
            source.backup(destination)
        print('Database backup saved:',backupfile)
        return
    if cmd!='serve':raise SystemExit('Use: python app.py [serve | init-admin | end-of-day YYYY-MM-DD | end-of-day-yesterday | backup]')
    with db.db_connect() as c:
        if c.execute("SELECT COUNT(*) n FROM users WHERE role='admin'").fetchone()['n']==0:
            raise SystemExit('First-time setup required. Run: python app.py init-admin')
    host=os.environ.get('DASCAM_HOST','0.0.0.0')
    port=int(os.environ.get('DASCAM_PORT','8000'))
    stop=threading.Event()
    threading.Thread(target=scheduler_loop,args=(stop,),daemon=True,name='EOD-Snapshot').start()
    httpd=ThreadingHTTPServer((host,port),Handler)
    print(f'Davangere Smart City Asset Management: http://{host}:{port}')
    print('Data:',db.DB_PATH)
    print('Stop with Ctrl+C. For production use, place the server behind HTTPS authentication and protect database backups.')
    try:httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:print('\nStopping...')
    finally:stop.set();httpd.server_close()


if __name__=='__main__':main()

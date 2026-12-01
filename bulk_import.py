"""Minimal, safe Excel/CSV asset intake using only Python standard library."""
import csv,io,zipfile,xml.etree.ElementTree as ET,datetime,sqlite3
from pathlib import Path
import db
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
HEADERS=['category','serial_number','location','manufacturer','model','registered_on','condition','asset_name']

def parse_upload(name,data):
    if not name.lower().endswith(('.csv','.xlsx')):raise ValueError('Only .xlsx or .csv supported.')
    if len(data)>10*1024*1024:raise ValueError('Excel upload exceeds 10 MB.')
    if name.lower().endswith('.csv'):
        try: lines=list(csv.reader(io.StringIO(data.decode('utf-8-sig'))))
        except UnicodeDecodeError: raise ValueError('CSV must use UTF-8 encoding.')
    else:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if len(z.namelist())>600:raise ValueError('Too many components in Excel file.')
                if sum(x.file_size for x in z.infolist())>60*1024*1024:raise ValueError('Uncompressed Excel file too large.')
                shared=[]
                if 'xl/sharedStrings.xml' in z.namelist():
                    root=ET.fromstring(z.read('xl/sharedStrings.xml'))
                    shared=[''.join(t.text or '' for t in si.iter(NS+'t')) for si in root.findall(NS+'si')]
                sheets=sorted([n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')])
                if not sheets:raise ValueError('No Excel worksheet found.')
                root=ET.fromstring(z.read(sheets[0]))
                lines=[]
                for row in root.iter(NS+'row'):
                    vals={}
                    for cell in row.findall(NS+'c'):
                        addr=cell.get('r','');col=''.join(x for x in addr if x.isalpha()).upper()
                        idx=0
                        for ch in col:idx=idx*26+ord(ch)-64
                        idx-=1
                        if idx<0 or idx>99:continue
                        kind=cell.get('t');v=cell.find(NS+'v')
                        if kind=='inlineStr': value=''.join(x.text or '' for x in cell.iter(NS+'t'))
                        else:value=v.text if v is not None and v.text is not None else ''
                        if kind=='s' and value:value=shared[int(value)]
                        vals[idx]=value
                    if vals:lines.append([vals.get(i,'') for i in range(max(vals)+1)])
                    if len(lines)>5002:break
        except (zipfile.BadZipFile,ET.ParseError,IndexError,KeyError) as exc:
            raise ValueError('Excel file is damaged or unsupported.') from exc
    if not lines:raise ValueError('Excel/CSV contains no records.')
    headers=[str(x).strip().lower().replace(' ','_') for x in lines[0]]
    aliases={'serial':'serial_number','serial_no':'serial_number','serial_numbers':'serial_number',
             'manufacturer_name':'manufacturer','make':'manufacturer','model_number':'model',
             'date':'registered_on','registration_date':'registered_on','asset_category':'category',
             'asset_location':'location','current_location':'location','title':'asset_name','item_name':'asset_name','asset_title':'asset_name'}
    headers=[aliases.get(x,x) for x in headers]
    if 'serial_number' not in headers:raise ValueError('Excel first row must include serial_number. Use the downloadable template.')
    result=[]
    for rownum,vals in enumerate(lines[1:],2):
        mapped={headers[i]:str(vals[i]).strip() for i in range(min(len(headers),len(vals)))}
        if any(mapped.values()):result.append((rownum,mapped))
    if len(result)>5000:raise ValueError('Import limited to 5,000 asset rows at a time.')
    return result

def normalize_date(v):
    v=(v or '').strip()
    if not v:return db.today()
    # Excel numeric-date serials (1900 date system).
    try:
        f=float(v)
        if f>10000 and f<100000:return (datetime.date(1899,12,30)+datetime.timedelta(days=int(f))).isoformat()
    except ValueError:pass
    for fmt in ('%Y-%m-%d','%d-%m-%Y','%d/%m/%Y','%m/%d/%Y'):
        try:return datetime.datetime.strptime(v[:10],fmt).date().isoformat()
        except ValueError:pass
    raise ValueError('Invalid registered_on date: use YYYY-MM-DD.')

def import_assets(rows,defaults,actor):
    with db.db_connect() as c:
        categories={x['name'].casefold():x['id'] for x in c.execute('SELECT id,name FROM categories WHERE 1')}
        locs={x['name'].casefold():x['id'] for x in c.execute('SELECT id,name FROM locations WHERE active=1')}
        existing={x['serial_number'].casefold() for x in c.execute('SELECT serial_number FROM assets WHERE serial_number IS NOT NULL')}
        valid_ids={x['id'] for x in c.execute('SELECT id FROM categories')}
        valid_loc_ids={x['id'] for x in c.execute("SELECT id FROM locations WHERE active=1 AND kind IN ('STORE_ROOM','FIELD_ROOM','FIELD_SITE','ICCC')")}
    result={'created':0,'duplicates':0,'errors':[]}
    cat_default=int(defaults.get('default_category_id') or 0)
    loc_default=int(defaults.get('default_location_id') or 0)
    for rownum,row in rows:
        try:
            serial=row.get('serial_number','').strip()
            if not serial:raise ValueError('Missing serial_number.')
            if serial.casefold() in existing:
                result['duplicates']+=1;continue
            cv=row.get('category','').strip();lv=row.get('location','').strip()
            # Missing category/location take explicit 'Different' labels, not invented sites.
            cat=categories.get(cv.casefold(),0) if cv else (cat_default or categories['different'])
            loc=locs.get(lv.casefold(),0) if lv else (loc_default or locs['different'])
            if cat not in valid_ids:raise ValueError('Unknown category: '+(cv or '(blank)'))
            if loc not in valid_loc_ids:raise ValueError('Unknown or invalid location (check Accepted Locations tab): '+(lv or '(blank)'))
            reg=normalize_date(row.get('registered_on',''))
            condition=row.get('condition','').strip().upper().replace(' ','_') or 'NOT_TESTED'
            if condition not in db.CONDITIONS:raise ValueError('Invalid condition: '+condition)
            f={'category_id':str(cat),'serial_number':serial,'location_id':str(loc),
               'manufacturer':row.get('manufacturer','').strip() or defaults.get('default_manufacturer','').strip() or 'Different',
               'model':row.get('model','').strip() or 'Different',
               'asset_name':row.get('asset_name','').strip() or 'Different',
               'registered_on':reg,'condition':condition,
               'remarks':'Registered by bulk Excel upload; blank values labelled Different for review'}
            db.new_asset(f,actor,allow_import_field_site=True)
            existing.add(serial.casefold());result['created']+=1
        except (ValueError,sqlite3.IntegrityError,KeyError) as e:
            result['errors'].append((rownum,str(e)[:250]))
    return result

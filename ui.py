"""Dependency-free, server-rendered UI components."""
import html
import json
from urllib.parse import quote
from db import STATUSES, CONDITIONS, KINDS, today


def h(x):
    return html.escape('' if x is None else str(x),quote=True)


def status_pill(x):
    val=str(x or '')
    good=val in ('INSTALLED','GOOD','RECEIPT','REGISTER','ACTIVE','SPARE')
    warn=val in ('FAULTY','DAMAGED','ARCHIVED','ISSUE')
    cl='ok' if good else ('bad' if warn else 'neutral')
    return f'<span class="pill {cl}">{h(val.replace("_"," ").title())}</span>'


def csrf(user):
    return f'<input type="hidden" name="csrf" value="{h(user["csrf_token"])}">'


def select(name, options, selected='', required=True):
    items=[]
    for value,label in options:
        is_sel=' selected' if str(value)==str(selected) else ''
        items.append(f'<option value="{h(value)}"{is_sel}>{h(label)}</option>')
    req='required' if required else ''
    return f'<select name="{h(name)}" {req}><option value="">Choose...</option>{"".join(items)}</select>'


def field(label,name,value='',type='text',required=False,help_text='',extra=''):
    req='required' if required else ''
    helper=f'<small class="help">{h(help_text)}</small>' if help_text else ''
    return f'<label class="form-field"><span>{h(label)}{" *" if required else ""}</span><input type="{h(type)}" name="{h(name)}" value="{h(value)}" {req} {extra}>{helper}</label>'


def text_area(label,name,value='',required=False):
    req='required minlength="5"' if required else ''
    return f'<label class="form-field wide"><span>{h(label)}{" *" if required else ""}</span><textarea name="{h(name)}" rows="3" {req}>{h(value)}</textarea></label>'


def named_select(label,name,values,selected=''):
    return f'<label class="form-field"><span>{h(label)} *</span>{select(name,values,selected)}</label>'


def button(text, style='primary'):
    return f'<button class="btn {h(style)}" type="submit">{h(text)}</button>'


def layout(title,body,user,notice='',error='',active=''):
    if not user:
        return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)} • Davangere Asset Manager</title><link rel="icon" href="/static/primary_logo.png"><link rel="stylesheet" href="/static/style.css"></head><body class="login-page">{body}</body></html>'''
    nav=[('dashboard','/','Dashboard','▦'),('assets','/assets','Asset Register','▣'),
         ('spares','/spares','Spares & Stock','▤'),('locations','/locations','Locations','⌖'),('location-groups','/locations/groups','Grouped Locations','⊞'),
         ('activity','/activity','Movement History','⇄'),('repairs','/repairs','Repair Tracking','⚒'),('reports','/reports/daily','Daily EOD Report','▥'),
         ('categories','/categories','Categories','◫')]
    if user['role']=='admin': nav.append(('users','/users','Users & Roles','♙'))
    links=''.join(f'<a class="nav-link {"selected" if active==key else ""}" href="{url}"><span class="nav-icon">{ico}</span>{label}</a>' for key,url,label,ico in nav)
    msg=f'<div class="alert success">{h(notice)}</div>' if notice else ''
    err=f'<div class="alert danger">{h(error)}</div>' if error else ''
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)} | Davangere Smart City</title><link rel="icon" href="/static/primary_logo.png"><link rel="stylesheet" href="/static/style.css"></head><body>
    <div class="app-shell"><aside class="sidebar">
       <a href="/" class="brand"><img src="/static/primary_logo.png" alt="Smart City programme logo"><div><strong>DAVANGERE</strong><span>SMART CITY</span><small>Asset Management System</small></div></a>
       <div class="nav-caption">WORKSPACE</div><nav>{links}</nav>
       <div class="sidebar-foot"><img src="/static/smart_city_logo.png" alt="Smart Cities Mission"><div><b>Smart Cities Mission</b><small>Inventory, custody & movement</small></div></div>
    </aside><main class="main"><header class="topbar"><button class="menu-toggle" type="button" id="menu-toggle" aria-label="Toggle navigation">☰</button><div class="topname">Davangere Smart City <span class="muted">/ {h(title)}</span></div><div class="account"><div class="avatar">{h(user['fullname'][:1].upper())}</div><div class="account-text"><b>{h(user['fullname'])}</b><small>{h(user['role'].title())}</small></div><form method="post" action="/logout">{csrf(user)}<button type="submit" class="text-btn">Sign out</button></form></div></header>
    <div class="page-container">{msg}{err}{body}<footer class="footer">Davangere Smart City Asset Management System • Audit-first inventory • IST (UTC+05:30)</footer></div></main></div>
    <script src="/static/app.js" defer></script></body></html>'''


def login_page(error=''):
    error_html=f'<div class="alert danger">{h(error)}</div>' if error else ''
    return f'''<div class="login-card"><div class="login-logos"><img class="l-primary" src="/static/primary_logo.png" alt="Smart City Logo"><img class="l-city" src="/static/smart_city_logo.png" alt="Smart Cities Mission"></div><h1>Asset Management Portal</h1><p>Davangere Smart City · Secure staff access</p>{error_html}<form action="/login" method="post" class="login-form"><label>Username<input autocomplete="username" name="username" required autofocus></label><label>Password<input autocomplete="current-password" name="password" type="password" required></label><button class="btn primary" type="submit">Sign in to Dashboard</button></form><small>For authorized Smart City asset management personnel only.</small></div>'''


def header(title, subtitle='',actions=''):
    return f'<div class="page-head"><div><h1>{h(title)}</h1><p>{h(subtitle)}</p></div><div class="page-actions">{actions}</div></div>'


def card_stat(label,value,foot='',icon='▣',variant=''):
    return f'<div class="stat {h(variant)}"><div class="stat-top"><span>{h(label)}</span><span class="stat-icon">{icon}</span></div><strong>{h(value)}</strong><small>{h(foot)}</small></div>'


def dashboard(data, manager):
    count=data['count']
    total_active=sum(count.get(status,0) for status in ('INSTALLED','SPARE','FAULTY','UNDER_REPAIR','IN_TRANSIT'))
    top=header('Asset Management Dashboard','Davangere Smart City inventory, assignments and component life cycles')
    def link_card(label,value,foot,icon,url,variant=''):
        return f'<a class="kpi-link" href="{h(url)}">'+card_stat(label,value,foot,icon,variant)+'</a>'
    stats='<section class="stats-grid">'+''.join([
        link_card('Active assets',total_active,'Unique active asset tags','▣','/assets?status_group=active'),
        link_card('Installed equipment',count.get('INSTALLED',0),'At installed locations','⌖','/assets?status=INSTALLED'),
        link_card('Ready spares',count.get('SPARE',0),'Serialized spare assets','▤','/assets?status=SPARE'),
        link_card('Faulty / repair',count.get('FAULTY',0)+count.get('UNDER_REPAIR',0),'Needs attention','⚠','/assets?status_group=faulty_repair','attention'),
        link_card('New today',data['new_assets'],'Assets registered today','＋','/assets?registered_today=1'),
        link_card('Movement entries today',data['events']+data['spare_transactions'],'Today’s movement log','⇄','/activity?date=today'),
        link_card('Discarded items',count.get('DISCARDED',0),'Excluded from active assets','✕','/assets?status=DISCARDED'),
        link_card('Component replacements',data.get('replacement_count',0),'Replacement cycles, not extra assets','↺','/replacements')
    ])+'</section>'
    locations=''.join(f'<tr><td><strong>{h(row["name"])}</strong><small class="subline">{h(row["kind"].replace("_"," ").title())}</small></td><td>{row["assets"]}</td></tr>' for row in data['locs'] if row['assets'])
    warnings=''.join(f'<div class="warning-line"><span><strong>{h(r["serial_number"] or r["asset_tag"])}</strong><small>{h(r["asset_name"])} — {h(r["repair_destination"])}</small></span><b>{max(0,r["days_open"] or 0)} days</b></div>' for r in data.get('repairs_open',[])) or '<p class="empty-inline">No equipment currently under repair.</p>'
    activity=''.join(f'<tr><td>{h(r["created_at"][:16].replace("T"," "))}</td><td>{status_pill(r["event_type"])}</td><td><a href="/assets?search={quote(r["asset_tag"])}">{h(r["asset_tag"])}</a><small class="subline">{h(r["asset_name"])}</small></td><td>{h(r["fullname"])}</td></tr>' for r in data['recent']) or '<tr><td colspan="4" class="empty">No asset activity yet.</td></tr>'
    return top+stats+f'''<section class="dashboard-panels"><div class="panel"><div class="panel-title"><h2>Location & Room Overview</h2><a href="/locations/groups">Grouped sites</a></div><div class="table-wrap"><table><thead><tr><th>Location</th><th>Serialized assets</th></tr></thead><tbody>{locations}</tbody></table></div></div><div class="panel"><div class="panel-title"><h2>Repair Tracking</h2><a href="/repairs">Open repair register</a></div>{warnings}<div class="note">Repair days are counted from dispatch.</div></div></section><section class="panel"><div class="panel-title"><h2>Recent Asset Changes</h2><a href="/activity">Complete audit history</a></div><div class="table-wrap"><table><thead><tr><th>Time (IST)</th><th>Action</th><th>Asset</th><th>By</th></tr></thead><tbody>{activity}</tbody></table></div></section>'''


def assets_list(rows, filters, categories, locations, manager, assigned_systems=None):
    parent_ids={r['parent_id'] for r in locations if r.get('parent_id')}
    main_sites=[(r['id'],r['name']) for r in locations if r['id'] in parent_ids]
    actions='<a class="btn primary" href="/assets/new">+ Add Asset</a>' if manager else ''
    actions+='<a class="btn secondary" href="/assets/import">Bulk Excel Import</a><a class="btn secondary" href="/export/assets.csv">Export CSV</a>'
    filt=f'''<form class="filter-bar" method="get"><input name="search" placeholder="Search asset tag, serial, device name, model..." value="{h(filters.get('search',''))}">
    {select('status',[('', 'All statuses')]+[(x,x.replace('_',' ').title()) for x in STATUSES], filters.get('status',''),False)}
    {select('location_group_id',[('', 'All main sites')]+main_sites,filters.get('location_group_id',''),False)}
    {select('location_id',[('', 'All locations')]+[(r['id'],r['name']) for r in locations],filters.get('location_id',''),False)}
    {select('assigned_system',[('', 'All systems')]+[(x,x) for x in (assigned_systems or ['ICCC','PCC','BMS'])],filters.get('assigned_system',''),False)}
    <input name="assigned_to" placeholder="Assigned to..." value="{h(filters.get('assigned_to',''))}">
    <button class="btn secondary" type="submit">Filter</button><a class="btn subtle" href="/assets">Reset</a></form>'''
    lines=''.join(f'''<tr><td><a class="strong-link" href="/assets/{r['id']}">{h(r['asset_tag'])}</a><small class="subline">{h(r['serial_number'] or 'OEM serial not recorded')}</small></td><td><b>{h(r['asset_name'])}</b><small class="subline">{h(r['manufacturer'])} {h(r['model'])}</small></td><td>{h(r['category_name'])}</td><td>{h(r['location_name'])}</td><td>{status_pill(r['status'])}</td><td>{h(r['condition'].replace('_',' ').title())}</td><td><a class="table-action" href="/assets/{r['id']}">View →</a></td></tr>''' for r in rows)
    return header('Asset Register','Add existing installed equipment directly at its field location, or receive new spares into either room',actions)+f'<section class="panel">{filt}<div class="table-wrap"><table><thead><tr><th>Asset ID / Serial</th><th>Asset</th><th>Category</th><th>Current location</th><th>Status</th><th>Condition</th><th></th></tr></thead><tbody>{lines or "<tr><td colspan=\'7\' class=\'empty\'>No matching assets. Register the first device to begin.</td></tr>"}</tbody></table></div><p class="muted table-footer">Showing {len(rows)} assets. Archived records remain accessible for audit purposes.</p></section>'


def asset_form(item,categories,locations,user,assigned_systems=None):
    editing=item is not None
    url=f'/assets/{item["id"]}/edit' if editing else '/assets/new'
    v=lambda k:item.get(k,'') if item else ''
    locfield=(f'<div class="form-field"><span>Current Location</span><div class="readonly">{h(v("location_name"))} — <a href="/assets/{item["id"]}/transfer">Move via transfer log</a></div></div>' if editing else named_select('Location','location_id',[(x['id'],x['name']) for x in locations],v('location_id')))
    content=''.join([
        named_select('Asset category','category_id',[(x['id'],x['name']) for x in categories],v('category_id')),
        field('Serial number','serial_number',v('serial_number'),required=True),
        locfield,
        field('Manufacturer (optional)','manufacturer',v('manufacturer')),
        field('Model number (optional)','model',v('model')),
        '<label class="form-field"><span>Assigned system (choose or type)</span>'
        '<input type="text" name="assigned_system" list="assigned-system-options" '
        f'value="{h(v("assigned_system"))}" maxlength="80" '
        'placeholder="Select or enter a system name" autocomplete="off">'
        '<datalist id="assigned-system-options">'
        + ''.join(f'<option value="{h(system)}">' for system in (assigned_systems or ['ICCC','PCC','BMS']))
        + '</datalist><small class="help">Choose an existing system, or type a new name. Optional.</small></label>', 
        field('Assigned to (person / team / section)','assigned_to',v('assigned_to')),
        field('Registration date','registered_on',v('registered_on') or today(),type='date'),
        named_select('Condition','condition',[(x,x.replace('_',' ').title()) for x in CONDITIONS],v('condition') or 'NOT_TESTED'),
        field('Item name (optional; category used automatically)','asset_name',v('asset_name')),
        '<label class="form-field"><span>Equipment photo (optional)</span><input type="file" name="photo" accept="image/png,image/jpeg,image/webp"></label>',
        text_area('Remarks (optional)','remarks')])
    actions='<a class="btn secondary" href="/assets">Back to Asset Register</a>'
    if not editing: actions+='<a class="btn secondary" href="/assets/import">Bulk Excel Import</a>'
    return header('Edit Asset' if editing else 'Register Asset',
                  'Only category, serial number and receiving room are essential. Register into Store Room or Field Room first; move to a field site later via Transfer.',actions)+f'<form class="panel editor" action="{url}" method="post" enctype="multipart/form-data">{csrf(user)}<div class="form-grid">{content}</div><div class="form-actions">{button("Save Asset" if editing else "Register Asset")}</div></form>'

def asset_detail(item,events,manager,admin,user):
    def li(label,value):return f'<div><span>{h(label)}</span><strong>{h(value or "—")}</strong></div>'
    detail=''.join([li('Asset Tag',item['asset_tag']),li('OEM Serial',item['serial_number']),li('Equipment',item['asset_name']),
      li('Category',item['category_name']),li('Manufacturer',item['manufacturer']),li('Model',item['model']),
      li('Location',item['location_name']),li('Assigned system',item.get('assigned_system')),
      li('Assigned to',item.get('assigned_to')),li('Installation point',item['install_point']),
      li('Status',item['status'].replace('_',' ').title()),li('Condition',item['condition'].replace('_',' ').title()),
      li('Purchased',item['purchase_date']),li('Warranty until',item['warranty_until']),
      li('Supplier',item['supplier']),li('Invoice',item['invoice_number']),li('Value (₹)',item['value_inr']),
      li('Registration Date',item.get('registered_on') or item['created_at'][:10]),li('Created In System',item['created_at'].replace('T',' ')[:16]),li('Last updated',item['updated_at'].replace('T',' ')[:16])])
    live=item['status']!='ARCHIVED'
    actions='<a class="btn secondary" href="/assets">Back</a>'
    if manager and live:
        if item['status']=='UNDER_REPAIR':actions+=f'<a class="btn primary" href="/assets/{item["id"]}/return-repair">↩ Return to Room</a><a class="btn secondary" href="/assets/{item["id"]}/replace">Replace Component</a>'
        elif item['status']!='DISCARDED':
            actions+=f'<a class="btn primary" href="/assets/{item["id"]}/transfer">⇄ Transfer Location</a><a class="btn secondary" href="/assets/{item["id"]}/repair">Send to Repair</a><a class="btn secondary" href="/assets/{item["id"]}/discard">Discard</a>'
        if item['status']!='DISCARDED':actions+=f'<a class="btn secondary" href="/assets/{item["id"]}/edit">Edit Details</a>'
    evt=''.join(f'''<div class="timeline-entry"><span class="timeline-point"></span><div><div class="timeline-title">{status_pill(e['event_type'])} <span>{h(e['created_at'].replace('T',' ')[:19])}</span></div><p>{h(e['remarks'])}</p><small>By {h(e['fullname'])} {f"· From {h(e['from_location'])} to {h(e['to_location'])}" if e['from_location']!=e['to_location'] and e['from_location'] else ''}</small>{f'<p><a href="/photos/{e["photo_id"]}" target="_blank">View attached photo</a></p>' if e.get('photo_id') else ''}</div></div>''' for e in events)
    archive=''
    if manager and live and item['status']!='DISCARDED':
        archive=f'<form class="danger-form" action="/assets/{item["id"]}/archive" method="post">{csrf(user)}<label>Archive / delete from active inventory (reason required)<textarea name="remarks" rows="2" minlength="5" placeholder="Specify disposal / decommissioning approval details" required></textarea></label><button type="submit" class="btn danger" data-confirm="Archive this asset? It stays in the audit log and can be restored by an administrator.">Archive Asset</button></form>'
    if admin and not live:
        archive=f'<form class="danger-form" action="/assets/{item["id"]}/restore" method="post">{csrf(user)}<label>Restoration reason<textarea name="remarks" rows="2" minlength="5" required></textarea></label>{button("Restore to Spare")}</form>'
    photo=f'<p><img style="max-width:320px;max-height:240px;object-fit:contain" src="/photos/{item["latest_photo_id"]}" alt="Equipment photograph"></p>' if item.get('latest_photo_id') else '<p class="muted">No photo uploaded (optional).</p>'
    return header(item['asset_tag'],item['asset_name'],actions)+photo+f'<section class="detail-cols"><div class="panel"><div class="panel-title"><h2>Asset Information</h2>{status_pill(item["status"])}</div><div class="detail-grid">{detail}</div><div class="note"><b>Description:</b> {h(item["notes"] or "No additional notes")}</div>{archive}</div><div class="panel"><div class="panel-title"><h2>Complete Asset Audit Trail</h2><span class="muted">{len(events)} entries</span></div><div class="timeline">{evt or "No history."}</div></div></section>'


def replacement_form(item,locations,user):
    allowed=[(x['id'],x['name']) for x in locations if x['active'] and x['kind'] in ('STORE_ROOM','FIELD_ROOM','FIELD_SITE','ICCC')]
    content=''.join([
        field('Replacement component serial number','new_serial',required=True),
        field('New manufacturer','new_manufacturer',item['manufacturer']),
        field('New model number','new_model',item['model']),
        named_select('New component condition','new_condition',[(x,x.replace('_',' ').title()) for x in CONDITIONS],'GOOD'),
        named_select('Install / receive replacement at','to_location_id',allowed),
        '<label class="form-field"><span>Replacement photo (optional)</span><input type="file" name="photo" accept="image/jpeg,image/png,image/webp"></label>',
        text_area('Replacement reason, old component disposition and approval reference','remarks',required=True)
    ])
    return header('Replace Component Under Same Asset Tag',
        f'{item["asset_tag"]} • Old serial {item["serial_number"]}',
        f'<a class="btn secondary" href="/assets/{item["id"]}">Back</a>')+ f'<form method="post" enctype="multipart/form-data" action="/assets/{item["id"]}/replace" class="panel editor">{csrf(user)}<div class="note">The asset tag and asset count remain unchanged. Old serial is permanently recorded in replacement history. Open repair is closed when replacement is registered.</div><div class="form-grid">{content}</div><div class="form-actions">{button("Record Replacement")}</div></form>'


def replacement_table(rows):
    body=''.join(f'<tr><td><a href="/assets/{r["asset_id"]}">{h(r["asset_tag"])}</a></td><td>{h(r["old_serial"])}</td><td>{h(r["new_serial"])}</td><td>{h(r["return_location"])}</td><td>{h(r["created_at"][:16])}</td><td>{h(r["fullname"])}</td><td>{h(r["reason"])}</td></tr>' for r in rows)
    return '<section class="panel"><h2>Component Replacement Cycles</h2><div class="table-wrap"><table><thead><tr><th>Permanent Tag</th><th>Old Serial</th><th>New Serial</th><th>Returned To</th><th>Date</th><th>By</th><th>Reason</th></tr></thead><tbody>'+ (body or '<tr><td colspan="7">No replacements recorded.</td></tr>')+'</tbody></table></div></section>'


def location_groups_page(rows,manager,user):
    parents={r['id']:r for r in rows if not r['parent_id']}
    byparent={}
    for r in rows:
        if r['parent_id']:byparent.setdefault(r['parent_id'],[]).append(r)
    parts=[]
    for key,parent in parents.items():
        children=byparent.get(key,[])
        total=parent['direct_assets']+sum(x['direct_assets'] for x in children)
        items=''.join(f'<li><a href="/assets?location_id={x["id"]}">{h(x["name"])}</a> — {x["direct_assets"]} assets</li>' for x in children)
        parts.append(f'<details class="panel" style="margin-bottom:12px"><summary><b>{h(parent["name"])}</b> · {total} assets · {len(children)} sublocations</summary><p><a class="btn secondary" href="/assets?location_group_id={key}">View all assets at this location</a></p><ul>{items}</ul></details>')
    manager_form=''
    if manager:
        childopts=[(r['id'],r['name']) for r in rows if r['kind'] in ('FIELD_SITE','ICCC') and r['id'] not in byparent]
        paropts=[(r['id'],r['name']) for r in rows if not r['parent_id'] and r['kind'] in ('FIELD_SITE','ICCC')]
        manager_form='<section class="panel"><h2>Group a Sublocation Under a Main Site</h2><form method="post" action="/locations/group">'+csrf(user)+'<div class="form-grid">'+named_select('Child camera / component location','child_id',childopts)+named_select('Parent site','parent_id',paropts)+text_area('Reason for grouping','remarks',required=True)+'</div><div class="form-actions">'+button('Save Location Group')+'</div></form></section>'
    return header('Grouped Locations','Parent sites contain individual camera points, poles and equipment locations.')+manager_form+''.join(parts)


def asset_transfer(item,locations,user):
    source=item['location_name']
    if item['status']=='UNDER_REPAIR' or item['status']=='DISCARDED':
        return header('Not transferable','Use Repair Tracking to return assets from the repair center.')
    opts=[(x['id'],x['name']+' ('+x['kind'].replace('_',' ').title()+')') for x in locations if x['id']!=item['location_id'] and x['kind'] not in ('REPAIR_CENTER','OTHER')]
    src_kind=next((x['kind'] for x in locations if x['id']==item['location_id']), 'FIELD_SITE')
    movements=[]
    if src_kind=='STORE_ROOM':movements=[('STORE_TO_FIELD','Store Room → Field Room'),('ROOM_TO_LOCATION','Store Room → Installed Location')]
    elif src_kind=='FIELD_ROOM':movements=[('FIELD_TO_STORE','Field Room → Store Room'),('ROOM_TO_LOCATION','Field Room → Installed Location')]
    else:movements=[('LOCATION_TO_LOCATION','Installed Location → Another Location'),('LOCATION_TO_ROOM','Installed Location → Store Room / Field Room')]
    return header('Move by Serial Number',f'{item["asset_tag"]} • Serial: {item["serial_number"]}',f'<a class="btn secondary" href="/assets/{item["id"]}">Back to Asset</a>')+f'''<form action="/assets/{item['id']}/transfer" method="post" enctype="multipart/form-data" class="panel editor narrow">{csrf(user)}<div class="note"><b>From:</b> {h(source)} — {h(item['asset_name'])}</div><div class="form-grid">{named_select('Movement type','movement_type',movements)}{named_select('Destination location','to_location_id',opts)}{field('New pole / installation point','install_point',item['install_point'])}<label class="form-field"><span>Movement photo (optional; JPG/PNG/WebP, up to 3MB)</span><input type="file" name="photo" accept="image/jpeg,image/png,image/webp"></label>{text_area('Reason / receiver name / movement comments','remarks',required=True)}</div><div class="note">The system checks that the selected direction matches the actual room or installed-site locations.</div><div class="form-actions">{button('Record Serial Number Movement')}</div></form>'''


def lifecycle_form(item,action,locations,user):
    if action=='repair':
        title='Send to Repair';extra=field('Repair vendor / workshop name','repair_vendor',required=True)
    elif action=='return-repair':
        title='Return From Repair';extra=named_select('Receive back into room','to_location_id',[(x['id'],x['name']) for x in locations if x['kind'] in ('STORE_ROOM','FIELD_ROOM')])
    else:title='Discard Equipment';extra='<div class="note">Discard records are retained permanently. The item cannot be moved again.</div>'
    photo_required=' required' if action=='discard' else ''
    photo_label='Discard evidence photo (mandatory)' if action=='discard' else 'Photo evidence (optional)'
    return header(title,f'{item["asset_tag"]} • {item["serial_number"]} • {item["asset_name"]}')+f'<form method="post" enctype="multipart/form-data" action="/assets/{item["id"]}/{action}" class="panel editor narrow">{csrf(user)}{extra}<label class="form-field"><span>{photo_label}</span><input type="file" name="photo" accept="image/jpeg,image/png,image/webp"{photo_required}></label>{text_area("Mandatory comments / condition / handover details","remarks",required=True)}<div class="form-actions">{button(title)}</div></form>'


def serialized_stock_page(rows,manager):
    store=sum(x['location_name']=='Store Room' for x in rows);field=sum(x['location_name']=='Field Room' for x in rows)
    lines=''.join(f'<tr><td><a href="/assets/{x["id"]}">{h(x["serial_number"] or x["asset_tag"])}</a></td><td>{h(x["asset_name"])}</td><td>{h(x["manufacturer"])} / {h(x["model"])}</td><td>{h(x["category_name"])}</td><td>{h(x["location_name"])}</td><td><a class="table-action" href="/assets/{x["id"]}/transfer">Move →</a></td></tr>' for x in rows)
    action='<a class="btn primary" href="/assets/new">+ Receive New Item</a>' if manager else ''
    action+='<a class="btn secondary" href="/assets/import">Bulk Excel Import</a><a class="btn secondary" href="/export/room-stock.csv">Export Room Stock CSV</a>'
    return header('Spares & Stock','Serial-numbered spares currently held in Store Room and Field Room.',action)+f'<section class="stats-grid compact">{card_stat("Store Room",store,"Serialized items")}{card_stat("Field Room",field,"Serialized items")}{card_stat("Total in Rooms",len(rows),"Individual items")}</section><section class="panel"><div class="note">Register individual assets using only category, serial and location. All new assets must be received into Store Room or Field Room first. Move them to installed sites via a logged Transfer.</div><div class="table-wrap"><table><thead><tr><th>Serial</th><th>Item Name</th><th>Manufacturer / Model</th><th>Category</th><th>Room</th><th>Action</th></tr></thead><tbody>{lines or "<tr><td colspan=6>No items received yet.</td></tr>"}</tbody></table></div></section>'


def asset_movement_log(rows):
    lines=[]
    for x in rows:
        before=json.loads(x['before_json']) if x['before_json'] else {}
        after=json.loads(x['after_json']) if x['after_json'] else {}
        loc=h(before.get('location_name','—'))+' → '+h(after.get('location_name','—'))
        lines.append(f'<tr><td>{h(x["created_at"][:19].replace("T"," "))}</td><td>{h(x["serial_number"] or x["asset_tag"])}</td><td>{h(x["event_type"].replace("_"," "))}</td><td>{loc}</td><td>{h(x["remarks"])}</td><td>{h(x["fullname"])}</td></tr>')
    return '<section class="panel"><div class="panel-title"><h2>Latest Movement & Edit Log</h2><a href="/activity">Full history</a></div><div class="table-wrap"><table><thead><tr><th>Time (IST)</th><th>Serial</th><th>Action</th><th>From → To</th><th>Comments</th><th>Manager</th></tr></thead><tbody>'+(''.join(lines) or '<tr><td colspan="6">No movements yet.</td></tr>')+'</tbody></table></div></section>'


def repair_page(rows,manager):
    items=''
    for r in rows:
        link=f'<a class="btn secondary" href="/assets/{r["asset_id"]}/return-repair">Return to Stock</a>' if manager else '—'
        items+=f'<tr><td><a href="/assets/{r["asset_id"]}">{h(r["serial_number"] or r["asset_tag"])}</a></td><td>{h(r["asset_name"])}</td><td>{h(r["repair_destination"])}</td><td>{h(r["sent_at"][:19].replace("T"," "))}</td><td><b>{max(0,r["days_open"] or 0)}</b> days</td><td>{h(r["sent_remarks"])}</td><td>{link}</td></tr>'
    return header('Repair Tracking','Track every device from dispatch until it is received back into a stock room.')+f'<section class="stats-grid compact">{card_stat("Open Repairs",len(rows),"Not yet returned")}{card_stat("Over 7 Days",sum((r["days_open"] or 0)>7 for r in rows),"Needs follow-up")}</section><section class="panel"><div class="table-wrap"><table><thead><tr><th>Serial Number</th><th>Asset</th><th>Repair Vendor</th><th>Sent On</th><th>Days Away</th><th>Comments</th><th>Action</th></tr></thead><tbody>{items or "<tr><td colspan=7>No devices currently under repair.</td></tr>"}</tbody></table></div></section>'


def spare_list(rows, manager):
    actions=('<a href="/spares/new" class="btn primary">+ New Spare Item</a>' if manager else '')+'<a href="/export/spares.csv" class="btn secondary">Export Stock CSV</a>'
    body=''.join(f'''<tr><td><a class="strong-link" href="/spares/{x['id']}">{h(x['sku'])}</a></td><td><b>{h(x['name'])}</b><small class="subline">{h(x['manufacturer'])} {h(x['model'])}</small></td><td>{h(x['category_name'])}</td><td>{x['store_qty']}</td><td>{x['field_qty']}</td><td><b>{x['total']}</b> {h(x['unit'])}</td><td>{status_pill('LOW' if x['total']<x['reorder_level'] else 'OK')}</td><td><a class="table-action" href="/spares/{x['id']}">Manage →</a></td></tr>''' for x in rows)
    return header('Spare Inventory','Track quantities independently in Store Room, Field Room and other authorized locations',actions)+f'''<section class="panel"><div class="note"><b>Important:</b> Individually serial-numbered equipment belongs in the Asset Register. Bulk consumable spares are managed here by SKU and quantity.</div><div class="table-wrap"><table><thead><tr><th>SKU / Stock Code</th><th>Item description</th><th>Category</th><th>Store Room</th><th>Field Room</th><th>Total</th><th>Reorder alert</th><th></th></tr></thead><tbody>{body or '<tr><td colspan="8" class="empty">No spare items yet. Add a SKU to begin.</td></tr>'}</tbody></table></div></section>'''


def spare_form(item,categories,user):
    editing=item is not None
    v=lambda k:item.get(k,'') if item else ''
    form=''.join([field('SKU / unique stock code','sku',v('sku'),required=True),
      field('Spare item name','name',v('name'),required=True),
      named_select('Asset category','category_id',[(r['id'],r['name']) for r in categories],v('category_id')),
      field('Stock unit','unit',v('unit') or 'Nos',required=True),
      field('Manufacturer','manufacturer',v('manufacturer')),
      field('Model / part number','model',v('model')),
      field('Minimum stock alert level','reorder_level',v('reorder_level') if editing else 0,type='number',extra='min="0" step="1"'),
      text_area('Specification / description','notes',v('notes')),
      text_area('Remarks / reason','remarks',required=True)])
    return header('Edit Spare Master' if editing else 'Add New Spare SKU','After adding a new SKU, use Receive Stock to record the arriving quantity.',
                  '<a class="btn secondary" href="/spares">Back to Inventory</a>')+f'<form class="panel editor" method="post" action="{f"/spares/{item["id"]}/edit" if editing else "/spares/new"}">{csrf(user)}<div class="form-grid">{form}</div><div class="form-actions">{button("Save Spare Item")}</div></form>'


def spare_detail(item,balances,movements,master_events,manager,admin,user):
    actions='<a class="btn secondary" href="/spares">Back</a>'
    if manager and item["active"]:
        actions+=f'<a class="btn primary" href="/spares/{item["id"]}/receipt">+ Receive Stock</a><a class="btn secondary" href="/spares/{item["id"]}/transfer">⇄ Transfer</a><a class="btn secondary" href="/spares/{item["id"]}/issue">Issue</a><a class="btn secondary" href="/spares/{item["id"]}/adjust">Adjust</a><a class="btn secondary" href="/spares/{item["id"]}/edit">Edit Master</a>'
    b=''.join(f'<tr><td>{h(x["name"])}</td><td>{h(x["kind"].replace("_"," ").title())}</td><td><b>{x["quantity"]}</b> {h(item["unit"])}</td></tr>' for x in balances)
    m=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["movement_type"].replace("_"," "))}</td><td>{h(x["location_name"])}</td><td class="num {"plus" if x["qty_delta"]>0 else "minus"}">{"+" if x["qty_delta"]>0 else ""}{x["qty_delta"]}</td><td>{h(x["reference_number"])}</td><td>{h(x["remarks"])}</td><td>{h(x["fullname"])}</td></tr>' for x in movements)
    archive=''
    if manager and item['active']:
        archive=f'<section class="panel"><h2>Archive / Remove Spare SKU</h2><p class="muted">The SKU can only be archived after stock reaches zero in every location. Movement history is retained.</p><form method="post" action="/spares/{item["id"]}/archive">{csrf(user)}{text_area("Reason / comments for removal","remarks",required=True)}<div class="form-actions"><button class="btn danger" type="submit" data-confirm="Archive this spare SKU after stock reconciliation?">Archive Spare SKU</button></div></form></section>'
    if admin and not item['active']:
        archive=f'<section class="panel"><h2>Restore archived spare SKU</h2><form method="post" action="/spares/{item["id"]}/restore">{csrf(user)}{text_area("Reason for restoration","remarks",required=True)}<div class="form-actions">{button("Restore Spare SKU")}</div></form></section>'
    master_log=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["action"])}</td><td>{h(x["details"])}</td><td>{h(x["fullname"])}</td></tr>' for x in master_events)
    master_panel=f'<section class="panel"><h2>Spare Master Edit / Archive History</h2><div class="table-wrap"><table><thead><tr><th>Date / Time</th><th>Action</th><th>Comments</th><th>Manager</th></tr></thead><tbody>{master_log}</tbody></table></div></section>'
    return header(item['sku'],item['name'],actions)+f'''<section class="stats-grid compact">{card_stat('Total available',sum(x['quantity'] for x in balances),item['unit'],'▤')}{card_stat('Minimum desired stock',item['reorder_level'],'Reorder threshold','⚑')}{card_stat('Current locations',sum(x['quantity']>0 for x in balances),'Locations holding stock','⌖')}</section><section class="panel"><h2>Item Master</h2><div class="detail-grid">{''.join(f'<div><span>{h(k)}</span><strong>{h(v)}</strong></div>' for k,v in [('Category',item['category_name']),('Manufacturer',item['manufacturer']),('Model',item['model']),('Unit',item['unit']),('Description',item['notes'])])}</div></section><section class="panel"><div class="panel-title"><h2>Location-wise Stock Balances</h2></div><div class="table-wrap"><table><thead><tr><th>Storage / Site</th><th>Type</th><th>Quantity</th></tr></thead><tbody>{b or '<tr><td colspan="3" class="empty">No receipts recorded yet.</td></tr>'}</tbody></table></div></section><section class="panel"><div class="panel-title"><h2>Immutable Stock Ledger</h2></div><div class="table-wrap"><table><thead><tr><th>Time (IST)</th><th>Type</th><th>Room</th><th>Qty ±</th><th>Receipt / challan</th><th>Reason / remarks</th><th>By</th></tr></thead><tbody>{m or '<tr><td colspan="7" class="empty">No stock activity.</td></tr>'}</tbody></table></div></section>'''+master_panel+archive


def stock_form(item,action,locations,balances,user):
    labels={'receipt':('Receive New Stock','Register new items arriving from vendor, purchase or return.'),
            'transfer':('Transfer Spare Stock','Move quantity from one room/location to another with a movement log.'),
            'issue':('Issue Spare Stock','Deduct quantity from a room when issued for field use / installation.'),
            'adjust':('Adjust Stock Balance','Signed adjustment for physical stock reconciliation; a reason is mandatory.')}
    title,desc=labels[action]
    current={x['location_id']:x['quantity'] for x in balances}
    options=[(x['id'],f'{x["name"]} — available {current.get(x["id"],0)}') for x in locations]
    flds=named_select('Room / source location','location_id',options)
    if action=='transfer': flds+=named_select('Destination location','to_location_id',[(x['id'],x['name']) for x in locations])
    flds+=field('Quantity' + (' (+/- signed)' if action=='adjust' else ''),'quantity',type='number',required=True,extra='step="1"')
    flds+=field('Invoice / stock register / challan reference','reference_number')
    flds+=text_area('Mandatory movement comments / justification','remarks',required=True)
    return header(title,f'{item["sku"]} — {item["name"]} • {desc}',f'<a class="btn secondary" href="/spares/{item["id"]}">Back to Stock Item</a>')+f'<form class="panel editor narrow" method="post" action="/spares/{item["id"]}/{action}">{csrf(user)}<div class="form-grid">{flds}</div><div class="note">Negative balances are blocked. All receipts and issues are retained in the stock ledger with operator name and date/time.</div><div class="form-actions">{button(title)}</div></form>'


def locations_page(rows,user,manager):
    lines=''.join(f'<tr><td><b>{h(x["name"])}</b><small class="subline">{h(x["code"])}</small></td><td>{h(x["kind"].replace("_"," ").title())}</td><td>{h(x["address"])}</td><td>{status_pill("ACTIVE" if x["active"] else "ARCHIVED")}</td></tr>' for x in rows)
    form=''
    if manager:
        form=f'''<section class="panel"><h2>Add a Field Site or Storage Location</h2><form action="/locations/new" method="post">{csrf(user)}<div class="form-grid">{field('Location code','code',required=True,help_text='Example: ANJ-LPU-01')}{field('Name / location identifier','name',required=True,help_text='Example: Anjaneya Badavane Junction')}{named_select('Location type','kind',[(k,k.replace('_',' ').title()) for k in KINDS])}{field('Address / landmark','address')}{text_area('Reason for adding this location','remarks',required=True)}</div><div class="form-actions">{button('Create Location')}</div></form></section>'''
    return header('Smart City Locations','Two initial rooms are preconfigured. Add camera junctions, ICCC areas and other authorized asset sites.')+f'<section class="panel"><div class="table-wrap"><table><thead><tr><th>Location name</th><th>Location type</th><th>Address / landmark</th><th>Status</th></tr></thead><tbody>{lines}</tbody></table></div></section>'+form


def categories_page(rows,user,manager):
    body=''.join(f'<tr><td>{h(r["name"])}</td><td>{h(r["domain"])}</td></tr>' for r in rows)
    form=''
    if manager:
        form=f'<section class="panel"><h2>Add Equipment Category</h2><form action="/categories/new" method="post">{csrf(user)}<div class="form-grid">{field("Category name","name",required=True)}{field("Domain","domain",required=True,help_text="ITMS, ICCC, NETWORK, POWER, FIELD...")}{text_area("Reason / comments","remarks",required=True)}</div><div class="form-actions">{button("Add Category")}</div></form></section>'
    return header('Equipment Categories','Select or add the equipment category used for manual registration.')+f'<section class="panel"><table><thead><tr><th>Equipment category</th><th>Domain</th></tr></thead><tbody>{body}</tbody></table></section>'+form


def users_page(rows,user):
    content=''.join(f'<tr><td>{h(x["username"])}</td><td>{h(x["fullname"])}</td><td>{status_pill(x["role"].upper())}</td><td>{status_pill("ACTIVE" if x["active"] else "ARCHIVED")}</td></tr>' for x in rows)
    form=f'<section class="panel"><h2>Create Staff Account</h2><form action="/users/new" method="post">{csrf(user)}<div class="form-grid">{field("Username","username",required=True)}{field("Full name","fullname",required=True)}<label class="form-field"><span>Access role *</span>{select("role",[("manager","Asset Manager"),("viewer","Read-only Viewer"),("admin","System Administrator")])}</label>{field("Initial password (10+ characters)","password",type="password",required=True,extra="minlength=\"10\"")}{text_area("Reason / comments","remarks",required=True)}</div><div class="form-actions">{button("Create User")}</div></form></section>'
    return header('User Accounts','Role-based access: administrators manage accounts, managers maintain inventory, viewers read reports.')+f'<section class="panel"><table><thead><tr><th>Login</th><th>Name</th><th>Role</th><th>Status</th></tr></thead><tbody>{content}</tbody></table></section>'+form


def serial_lookup(query,found,manager):
    results=''
    for x in found:
        aid=x['id'];status=x['status']
        if manager and status=='UNDER_REPAIR':
            actions=f'<a class="btn primary" href="/assets/{aid}/return-repair">Return From Repair</a>'
        elif manager and status not in ('ARCHIVED','DISCARDED'):
            actions=f'<a class="btn primary" href="/assets/{aid}/transfer">Choose Transfer</a> <a class="btn secondary" href="/assets/{aid}/repair">Send to Repair</a> <a class="btn secondary" href="/assets/{aid}/discard">Discard</a>'
        else:actions=f'<a class="btn secondary" href="/assets/{aid}">View Status</a>'
        results+=f'<div class="note"><b>{h(x["serial_number"])} — {h(x["asset_name"])}</b><p>Current location: {h(x["location_name"])} | {h(status)}</p>{actions}</div>'
    if query and not found:results='<div class="alert danger">No asset has that exact serial number or asset tag.</div>'
    return header('Movement History','Find a serial number to select a transfer, repair dispatch, return or discard.')+f'<section class="panel"><h2>Select Item by Serial Number</h2><form method="get" action="/activity" class="filter-bar"><input name="serial" value="{h(query)}" placeholder="Enter manufacturer serial or DSCL asset tag" required><button class="btn primary" type="submit">Find Item</button></form>{results}</section>'


def activity_page(asset_events,stock_moves):
    a=''.join(
        f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td>'
        f'<td><a href="/assets?search={quote(x["asset_tag"])}">{h(x["asset_tag"])}</a></td>'
        f'<td>{status_pill(x["event_type"])}</td><td>{h(x["remarks"])}</td>'
        f'<td>{f'<a href="/photos/{x["photo_id"]}" target="_blank"><img class="audit-photo" src="/photos/{x["photo_id"]}" alt="Event evidence"></a>' if x.get("photo_id") else "No photo"}</td>'
        f'<td>{h(x["fullname"])}</td></tr>' for x in asset_events)
    s=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["sku"])}</td><td>{h(x["movement_type"])}</td><td>{h(x["location_name"])}</td><td>{"+" if x["qty_delta"]>0 else ""}{x["qty_delta"]}</td><td>{h(x["remarks"])}</td><td>{h(x["fullname"])}</td></tr>' for x in stock_moves)
    return header('Movement & Edit History','Permanent history including evidence photos for individual actions')+f'''<section class="panel"><h2>Asset Audit Entries</h2><div class="table-wrap"><table><thead><tr><th>Date & time (IST)</th><th>Asset ID</th><th>Action</th><th>Manager remarks</th><th>Photo evidence</th><th>By</th></tr></thead><tbody>{a or '<tr><td colspan="6" class="empty">No activity.</td></tr>'}</tbody></table></div></section><section class="panel"><h2>Recent Spare Stock Transactions</h2><div class="table-wrap"><table><thead><tr><th>Date & time</th><th>SKU</th><th>Action</th><th>Location</th><th>± Qty</th><th>Remarks</th><th>By</th></tr></thead><tbody>{s or '<tr><td colspan="7" class="empty">No stock movements.</td></tr>'}</tbody></table></div></section>'''


def daily_report(report, day, frozen=False):
    q=quote(day)
    buttonset=f'<a class="btn secondary" href="/reports/daily.csv?date={q}">Download Activity CSV</a><a class="btn secondary" href="/reports/daily.json?date={q}">Download Full JSON</a><button type="button" class="btn primary" data-print="true">Print / Save as PDF</button>'
    filterform=f'<form method="get" action="/reports/daily" class="report-date"><label>Report date (IST) <input type="date" name="date" value="{h(day)}" max="{today()}" required></label><button class="btn secondary" type="submit">View Date</button></form>'
    warning='End-of-day frozen snapshot' if frozen else ('Live / provisional – today is still in progress' if day==today() else 'Reconstructed historical balance from immutable ledgers; download an EOD snapshot when generated')
    stats='<div class="stats-grid compact">'+card_stat('Tracked assets',report['asset_count'],'Excludes archived items','▣')+card_stat('New assets',report['new_assets'],'Registered on selected date','＋')+card_stat('Asset transfers',report['asset_transfers'],'Moves on selected date','⇄')+card_stat('Spare transfers',report['spare_transfer_transactions'],'Transaction pairs counted once','▤')+'</div>'
    stat_rows=''.join(f'<tr><td>{h(k.replace("_"," ").title())}</td><td>{v}</td></tr>' for k,v in report['status_counts'].items())
    location_rows=''.join(f'<tr><td>{h(k)}</td><td>{v}</td></tr>' for k,v in sorted(report['location_counts'].items())) or '<tr><td colspan="2">No assets yet.</td></tr>'
    stock=''.join(f'<tr><td>{h(x["sku"])}</td><td>{h(x["name"])}</td><td>{h(x["location_name"])}</td><td>{x["qty"]}</td><td>{h(x["unit"])}</td></tr>' for x in report['spare_balances']) or '<tr><td colspan="5">No spare receipts.</td></tr>'
    assets=''.join(f'<tr><td>{h(x["asset_tag"])}</td><td>{h(x["serial_number"] or "—")}</td><td>{h(x["asset_name"])}</td><td>{h(x["category_name"])}</td><td>{h(x["location_name"])}</td><td>{h(x["status"])}</td></tr>' for x in report['assets']) or '<tr><td colspan="6">No assets registered as of this date.</td></tr>'
    changes=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["asset_tag"])}</td><td>{h(x["event_type"])}</td><td>{h(x["remarks"])}</td><td>{h(x["actor"])}</td></tr>' for x in report['asset_activity']) or '<tr><td colspan="5">No asset activity.</td></tr>'
    repairs=''.join(f'<tr><td>{h(x["serial_number"] or x["asset_tag"])}</td><td>{h(x["asset_name"])}</td><td>{h(x["repair_destination"])}</td><td>{h(x["sent_at"][:19])}</td><td>{h(x["sent_remarks"])}</td></tr>' for x in report.get('repairs_open_as_of',[])) or '<tr><td colspan="5">No open repairs.</td></tr>'
    masters=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["object_type"])}</td><td>{h(x["action"])}</td><td>{h(x["object_id"])}</td><td>{h(x["remarks"])}</td><td>{h(x["actor"])}</td></tr>' for x in report.get('master_activity',[])) or '<tr><td colspan="6">No master data changes.</td></tr>'
    moves=''.join(f'<tr><td>{h(x["created_at"].replace("T"," ")[:19])}</td><td>{h(x["sku"])}</td><td>{h(x["movement_type"])}</td><td>{h(x["location_name"])}</td><td>{x["qty_delta"]}</td><td>{h(x["remarks"])}</td><td>{h(x["actor"])}</td></tr>' for x in report['stock_activity']) or '<tr><td colspan="7">No spare movements.</td></tr>'
    def section(title,heads,body):
        return f'<section class="panel report-panel"><h2>{h(title)}</h2><div class="table-wrap"><table><thead><tr>{"".join(f"<th>{h(x)}</th>" for x in heads)}</tr></thead><tbody>{body}</tbody></table></div></section>'
    return header(f'Daily EOD Report — {day}','Complete physical asset, stockroom and movement reconciliation',buttonset)+f'<div class="panel report-controls">{filterform}<div class="note"><b>Report status:</b> {h(warning)}. Report generated at {h(report["generated_at"].replace("T"," "))} IST.</div></div>'+stats+f'<section class="dashboard-panels">{section("Asset Status Summary",["Status","Assets"],stat_rows)}{section("Location Summary",["Location","Assets"],location_rows)}</section>'+section('Spare Balance by Location',['SKU','Description','Location','Quantity','Unit'],stock)+section('Open Repair Tracking as of Date',['Serial','Asset','Repair Vendor','Sent on','Comments'],repairs)+section('Serial-numbered Asset Register (as of selected date)',['Asset Tag','OEM Serial','Item','Category','Location','Status'],assets)+section('Asset Registration, Edits & Transfers',['Date / Time','Asset','Event','Manager Comments','Performed By'],changes)+section('Spare Receipts, Issues & Transfers',['Date / Time','SKU','Movement','Location','± Qty','Manager Comments','Performed By'],moves)+section('New SKUs, Master Changes & User / Location Administration',['Date / Time','Type','Action','Record','Comments','Performed By'],masters)+f'<div class="note report-note">All times shown in India Standard Time. Transfers are recorded as two equal and opposite stock ledger entries. Archived assets are excluded from active stock, but retained in history. This report reflects recorded database entries; it is not a physical verification certificate.</div>'



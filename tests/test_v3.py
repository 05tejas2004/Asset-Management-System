import http.cookiejar
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
import urllib.error
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db,app,ui

class V3Workflow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        db.DB_PATH=Path(self.tmp.name)/'assets.sqlite3'
        app.REPORT_DIR=Path(self.tmp.name)/'reports'
        db.init_db();db.create_admin('manager','Manager','StrongPass12345!')
        with db.db_connect() as c:
            self.uid=c.execute('SELECT id FROM users LIMIT 1').fetchone()['id']
            self.cat=c.execute('SELECT id FROM categories LIMIT 1').fetchone()['id']
            self.store=c.execute("SELECT id FROM locations WHERE code='STORE'").fetchone()['id']
            self.field=c.execute("SELECT id FROM locations WHERE code='FIELD'").fetchone()['id']
        self.asset=dict(asset_name='CCTV',serial_number='CCTV-QA-2026',category_id=self.cat,location_id=self.store,status='SPARE',condition='GOOD',remarks='Received at store room',manufacturer='Huawei',model='ABC')
    def tearDown(self):self.tmp.cleanup()
    def test_manual_registration_requires_real_serial_and_room(self):
        with self.assertRaises(ValueError):db.new_asset({**self.asset,'serial_number':''},self.uid)
        a=db.new_asset(self.asset,self.uid)
        with self.assertRaises(Exception):db.new_asset(self.asset,self.uid)
        with db.db_connect() as c:self.assertEqual(db.asset_state(c,a)['location_name'],'Store Room')
    def test_transfer_direction_and_audit(self):
        a=db.new_asset(self.asset,self.uid)
        with self.assertRaises(ValueError):db.transfer_asset(a,self.field,'Shift to field',self.uid,movement_type='LOCATION_TO_LOCATION')
        db.transfer_asset(a,self.field,'Transferred to field room',self.uid,movement_type='STORE_TO_FIELD')
        with db.db_connect() as c:self.assertEqual(db.asset_state(c,a)['location_name'],'Field Room')
        self.assertEqual(db.get_report(db.today())['asset_transfers'],1)
    def test_repair_dispatch_and_return(self):
        a=db.new_asset(self.asset,self.uid)
        db.repair_action(a,'SEND_REPAIR',{'repair_vendor':'Repair Centre','remarks':'Sent device for diagnosis'},self.uid)
        self.assertEqual(len(db.open_repairs()),1)
        with self.assertRaises(ValueError):db.transfer_asset(a,self.field,'Cannot move in repair',self.uid,movement_type='STORE_TO_FIELD')
        db.repair_action(a,'RETURN_REPAIR',{'to_location_id':self.field,'remarks':'Returned after successful repair'},self.uid)
        self.assertEqual(len(db.open_repairs()),0)
        with db.db_connect() as c:self.assertEqual(db.asset_state(c,a)['status'],'SPARE')
    def test_discard_cannot_be_moved(self):
        a=db.new_asset(self.asset,self.uid)
        db.repair_action(a,'DISCARD',{'remarks':'Discard authorized after inspection'},self.uid)
        with self.assertRaises(ValueError):db.transfer_asset(a,self.field,'Not permitted',self.uid,movement_type='STORE_TO_FIELD')
    def test_photo_validation_and_private_storage(self):
        a=db.new_asset(self.asset,self.uid)
        blob=b'\x89PNG\r\n\x1a\n'+b'0'*100
        self.assertEqual(app.validated_photo({'photo':('device.png',blob)})[1],'image/png')
        with self.assertRaises(ValueError):app.validated_photo({'photo':('fake.jpg',b'not image')})
        db.save_asset_photo(a,blob,'image/png')
        with db.db_connect() as c:self.assertTrue(db.asset_state(c,a)['latest_photo_id'])
    def test_ui_and_report(self):
        a=db.new_asset(self.asset,self.uid)
        with db.db_connect() as c:
            item=db.asset_state(c,a)
            user=dict(c.execute('SELECT * FROM users LIMIT 1').fetchone());user['csrf_token']='test'
        self.assertIn('Store Room',ui.serialized_stock_page([dict(item,location_name='Store Room')],True))
        self.assertIn('Movement type',ui.asset_transfer(item,db.allowed_rows('locations'),user))
        self.assertIn('Select Item by Serial Number',ui.serial_lookup('',[],True))
        self.assertIn('Open Repair Tracking',ui.daily_report(db.get_report(db.today()),db.today()))
    def test_authenticated_web_pages_and_no_sheet_menu(self):
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        try:
            response=client.open(base+'/login').read().decode()
            self.assertIn('Asset Management Portal',response)
            payload=urllib.parse.urlencode({'username':'manager','password':'StrongPass12345!'}).encode()
            client.open(base+'/login',data=payload)
            for path in ('/','/assets','/assets/new','/spares','/activity','/repairs','/reports/daily'):
                body=client.open(base+path).read().decode()
                self.assertNotIn('Request could not be completed',body,path)
                self.assertNotIn('Source Inventory</a>',body)
            self.assertIn('Select Item by Serial Number',client.open(base+'/activity').read().decode())
        finally:server.shutdown();server.server_close()

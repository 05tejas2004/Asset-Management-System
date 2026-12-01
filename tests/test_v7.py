import pathlib, tempfile, unittest
import db

class Version7HierarchyReplacement(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.original=db.DB_PATH
        db.DB_PATH=pathlib.Path(self.tmp.name)/'test.sqlite3'
        db.init_db()
        self.user=db.create_admin('admin','Admin Test','Password123!')
        with db.db_connect() as c:
            self.admin=c.execute('SELECT id FROM users WHERE username=?',('admin',)).fetchone()['id']
            self.store=c.execute("SELECT id FROM locations WHERE code='STORE'").fetchone()['id']
            self.field=c.execute("SELECT id FROM locations WHERE code='FIELD'").fetchone()['id']
            self.category=c.execute("SELECT id FROM categories WHERE name='CCTV / Fixed Camera'").fetchone()['id']
            c.execute("INSERT INTO locations(code,name,kind,created_at) VALUES ('TEST-ANJ','Anjaneya Cotton Mill','FIELD_SITE',?)",(db.now(),))
            parent_id=c.execute("SELECT id FROM locations WHERE code='TEST-ANJ'").fetchone()['id']
            for i in range(1,5):
                c.execute("INSERT INTO locations(code,name,kind,parent_id,created_at) VALUES (?,?,?,?,?)",
                    (f'TEST-ANJ-{i}',f'Anjanaya_Cotton_Mill-ITMS-CAM-FIX-{i}','FIELD_SITE',parent_id,db.now()))
            c.execute("INSERT INTO locations(code,name,kind,created_at) VALUES ('TEST-AC','A.C_Circle-CAM-FIX-1','FIELD_SITE',?)",(db.now(),))
            self.parent=c.execute("SELECT id FROM locations WHERE name='Anjaneya Cotton Mill'").fetchone()['id']
            self.child=c.execute("SELECT id FROM locations WHERE name='Anjanaya_Cotton_Mill-ITMS-CAM-FIX-1'").fetchone()['id']

    def tearDown(self):
        db.DB_PATH=self.original
        self.tmp.cleanup()

    def test_hierarchy_seeded_and_grouped(self):
        locs=db.group_locations()
        c=next(x for x in locs if x['id']==self.child)
        self.assertEqual(c['parent_id'],self.parent)
        self.assertEqual(c['parent_name'],'Anjaneya Cotton Mill')
        self.assertGreaterEqual(len([x for x in locs if x['parent_id']==self.parent]),4)

    def test_group_other_location(self):
        with db.db_connect() as c:
            site=c.execute("SELECT id FROM locations WHERE name='A.C_Circle-CAM-FIX-1'").fetchone()['id']
        db.attach_location(site,self.parent,self.admin,'This camera point belongs to the Anjaneya parent')
        with db.db_connect() as c:
            self.assertEqual(c.execute('SELECT parent_id FROM locations WHERE id=?',(site,)).fetchone()['parent_id'],self.parent)

    def test_replacement_preserves_asset_count_and_tag(self):
        aid=db.new_asset({'category_id':str(self.category),'location_id':str(self.store),'serial_number':'OLD-001',
            'assigned_system':'ICCC','assigned_to':'Control Room Team'},self.admin)
        with db.db_connect() as c:original=db.asset_state(c,aid)
        db.repair_action(aid,'SEND_REPAIR',{'repair_vendor':'Workshop A','remarks':'Unit not working; repair required'},self.admin)
        db.replace_component(aid,{'new_serial':'NEW-002','new_manufacturer':'Huawei','new_model':'IPC-123',
            'to_location_id':str(self.field),'new_condition':'GOOD','remarks':'Faulty PCB replaced under approval'},self.admin)
        with db.db_connect() as c:
            changed=db.asset_state(c,aid)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM assets').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM replacement_cycles').fetchone()[0],1)
            self.assertIsNone(c.execute('SELECT returned_at FROM asset_repairs WHERE asset_id=?',(aid,)).fetchone()['returned_at']) if False else None
            self.assertIsNotNone(c.execute('SELECT returned_at FROM asset_repairs WHERE asset_id=?',(aid,)).fetchone()['returned_at'])
        self.assertEqual(changed['asset_tag'],original['asset_tag'])
        self.assertEqual(changed['serial_number'],'NEW-002')
        self.assertEqual(changed['assigned_system'],'ICCC')
        self.assertEqual(changed['assigned_to'],'Control Room Team')
        self.assertEqual(db.get_asset_counts()['replacement_count'],1)
        self.assertEqual(db.replacement_history(aid)[0]['old_serial'],'OLD-001')

    def test_replace_requires_open_repair(self):
        aid=db.new_asset({'category_id':str(self.category),'location_id':str(self.store),'serial_number':'OLD-050'},self.admin)
        with self.assertRaises(ValueError):
            db.replace_component(aid,{'new_serial':'NEW-050','to_location_id':str(self.field),'remarks':'Not permitted without repair'},self.admin)

if __name__=='__main__':unittest.main()

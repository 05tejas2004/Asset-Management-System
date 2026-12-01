import pathlib
import tempfile
import unittest
import db
import ui

class CustomAssignedSystemTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.original=db.DB_PATH
        db.DB_PATH=pathlib.Path(self.tmp.name)/'test.sqlite3'
        db.init_db()
        db.create_admin('admin','Admin','Password123!')
        with db.db_connect() as c:
            self.admin=c.execute('SELECT id FROM users WHERE username=?',('admin',)).fetchone()['id']
            self.store=c.execute("SELECT id FROM locations WHERE code='STORE'").fetchone()['id']
            self.category=c.execute("SELECT id FROM categories WHERE name='CCTV / Fixed Camera'").fetchone()['id']

    def tearDown(self):
        db.DB_PATH=self.original
        self.tmp.cleanup()

    def test_custom_system_create_edit_filter_options(self):
        aid=db.new_asset({'category_id':str(self.category),'location_id':str(self.store),
           'serial_number':'SYSTEM-V9-001','assigned_system':'  Smart Parking  '},self.admin)
        with db.db_connect() as c:
            asset=db.asset_state(c,aid)
        self.assertEqual(asset['assigned_system'],'SMART PARKING')
        self.assertIn('SMART PARKING',db.list_assigned_systems())
        form=ui.asset_form(asset,db.allowed_rows('categories'),db.allowed_rows('locations'),
             {'csrf_token':'token'},db.list_assigned_systems())
        self.assertIn('list="assigned-system-options"',form)
        self.assertIn('SMART PARKING',form)
        db.edit_asset(aid,{'category_id':str(self.category),'serial_number':'SYSTEM-V9-001',
            'assigned_system':'Video Analytics', 'assigned_to':'Operator One'},self.admin)
        with db.db_connect() as c:
            edited=db.asset_state(c,aid)
            matches=c.execute('SELECT COUNT(*) FROM assets WHERE assigned_system=?',('VIDEO ANALYTICS',)).fetchone()[0]
        self.assertEqual(edited['assigned_system'],'VIDEO ANALYTICS')
        self.assertEqual(edited['assigned_to'],'Operator One')
        self.assertEqual(matches,1)
        self.assertIn('VIDEO ANALYTICS',db.list_assigned_systems())

    def test_invalid_long_value_rolls_back(self):
        with self.assertRaises(ValueError):
            db.new_asset({'category_id':str(self.category),'location_id':str(self.store),
              'serial_number':'SYSTEM-V9-002','assigned_system':'X'*81},self.admin)
        with db.db_connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM assets').fetchone()[0],0)

if __name__=='__main__': unittest.main()

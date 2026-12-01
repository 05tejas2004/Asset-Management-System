import sys, tempfile, pathlib, unittest, csv, io
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import db, app, ui
from bulk_import import parse_upload, import_assets
class AssetV4Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=db.DB_PATH;db.DB_PATH=pathlib.Path(self.tmp.name)/'test.sqlite3';db.init_db();db.create_admin('admin','Test Admin','Password123!')
  with db.db_connect() as c:
   self.admin=c.execute('select id from users').fetchone()[0]
   self.cat=c.execute("select id from categories where name='CCTV / Fixed Camera'").fetchone()[0]
   c.execute("INSERT INTO locations(code,name,kind,created_at) VALUES ('TEST-ICCC','ICCC','FIELD_SITE',?)",(db.now(),))
   self.site=c.execute("select id from locations where name='ICCC'").fetchone()[0]
   self.store=c.execute("select id from locations where name='Store Room'").fetchone()[0]
 def tearDown(self):db.DB_PATH=self.old;self.tmp.cleanup()
 def test_located_and_minimal(self):
  aid=db.new_asset({'category_id':str(self.cat),'location_id':str(self.store),'serial_number':'A-1'},self.admin)
  with db.db_connect() as c:
   r=db.asset_state(c,aid)
   self.assertEqual(r['status'],'SPARE');self.assertEqual(r['registered_on'],db.today());self.assertEqual(r['manufacturer'],'')
 def test_reject_field_site_at_initial_registration(self):
  with self.assertRaisesRegex(ValueError,'Store Room or Field Room'):
   db.new_asset({'category_id':str(self.cat),'location_id':str(self.site),'serial_number':'SITE-1'},self.admin)
 def test_store(self):
  aid=db.new_asset({'category_id':str(self.cat),'location_id':str(self.store),'serial_number':'A-2'},self.admin)
  with db.db_connect() as c:self.assertEqual(db.asset_state(c,aid)['status'],'SPARE')
 def test_edit(self):
  aid=db.new_asset({'category_id':str(self.cat),'location_id':str(self.store),'serial_number':'A-3'},self.admin)
  db.edit_asset(aid,{'category_id':str(self.cat),'serial_number':'A-3','model':'M-9','manufacturer':'Huawei','condition':'GOOD','registered_on':'2025-01-20'},self.admin)
  with db.db_connect() as c:
   r=db.asset_state(c,aid);self.assertEqual(r['model'],'M-9');self.assertEqual(r['registered_on'],'2025-01-20');self.assertEqual(c.execute("select count(*) from asset_events where asset_id=?",(aid,)).fetchone()[0],2)
 def test_import_csv(self):
  data='category,serial_number,location,manufacturer,model,registered_on,condition\nCCTV / Fixed Camera,AAA,Store Room,,,,\nCCTV / Fixed Camera,AAA,Store Room,,,,\nCCTV / Fixed Camera,BBB,ICCC,,,,\n'
  rows=parse_upload('anything.csv',data.encode());res=import_assets(rows,{},self.admin)
  # V6+ permits existing installed sites during bulk onboarding.
  self.assertEqual((res['created'],res['duplicates'],len(res['errors'])),(2,1,0))
 def test_excel_template(self):
  path=pathlib.Path(__file__).resolve().parents[1]/'ASSET_BULK_IMPORT_TEMPLATE.xlsx'
  self.assertEqual(parse_upload('template.xlsx',path.read_bytes()),[])
 def test_location_directory(self):
  with db.db_connect() as c:self.assertGreaterEqual(c.execute('select count(*) from locations').fetchone()[0],5)
 def test_validation(self):
  with self.assertRaises(ValueError):db.new_asset({'category_id':str(self.cat),'location_id':str(self.site),'serial_number':''},self.admin)
  aid=db.new_asset({'category_id':str(self.cat),'location_id':str(self.store),'serial_number':'C-5'},self.admin)
  with self.assertRaises(Exception):db.new_asset({'category_id':str(self.cat),'location_id':str(self.store),'serial_number':'C-5'},self.admin)
if __name__=='__main__':unittest.main()

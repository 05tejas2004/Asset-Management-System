import pathlib, tempfile, unittest
import db, ui

class LatestConsolidationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.original=db.DB_PATH
        db.DB_PATH=pathlib.Path(self.temp.name)/'assets.sqlite3'
        db.init_db()
    def tearDown(self):
        db.DB_PATH=self.original
        self.temp.cleanup()
    def test_no_old_location_reseed(self):
        with db.db_connect() as c:
            count=c.execute("SELECT COUNT(*) FROM locations WHERE code LIKE 'SRC-%'").fetchone()[0]
        self.assertEqual(count,0)
        db.init_db()
        with db.db_connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM locations WHERE code LIKE 'SRC-%'").fetchone()[0],0)
    def test_custom_system_choices(self):
        self.assertTrue({'ICCC','PCC','BMS'}.issubset(set(db.list_assigned_systems())))
        self.assertEqual(db.normalize_assigned_system('new itms'), 'NEW ITMS')
    def test_dashboard_discard_and_replacement_kpis(self):
        markup=ui.dashboard(dict(count={},total=0,new_assets=0,events=0,spare_transactions=0,replacement_count=0,locs=[],repairs_open=[],recent=[]),False)
        self.assertIn('Discarded items',markup)
        self.assertIn('Component replacements',markup)
        self.assertIn('/activity?date=today',markup)

if __name__=='__main__':unittest.main()

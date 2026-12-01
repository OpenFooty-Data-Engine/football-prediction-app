import unittest
from app_canonical_scope_export import build_app_canonical_scope_export, APPROVAL_AUDIT_SQL

LEAGUES_SQL_NORM = " ".join("""SELECT league_id, name, country, competition_type, source_provider, provider_updated_at, collected_at FROM football_leagues ORDER BY league_id""".split())
SEASONS_SQL_NORM = " ".join("""SELECT season_id, league_id, name, start_date, end_date, is_current, source_provider, provider_updated_at, collected_at FROM football_seasons ORDER BY league_id, season_id""".split())

class Column:
    def __init__(self, name): self.name = name

class Cursor:
    def __init__(self):
        self.statements=[]; self.description=None; self.rows=[]
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def execute(self, sql):
        self.statements.append(sql)
        n=" ".join(sql.split())
        if n=="SET TRANSACTION READ ONLY": self.description=None; self.rows=[]
        elif n==LEAGUES_SQL_NORM:
            names=("league_id","name","country","competition_type","source_provider","provider_updated_at","collected_at")
            self.description=[Column(x) for x in names]
            self.rows=[("sportmonks:8","Premier League","England","league","sportmonks",None,None)]
        elif n==SEASONS_SQL_NORM:
            names=("season_id","league_id","name","start_date","end_date","is_current","source_provider","provider_updated_at","collected_at")
            self.description=[Column(x) for x in names]
            self.rows=[("sportmonks:28083","sportmonks:8","2026/27",None,None,True,"sportmonks",None,None)]
        elif n == " ".join(APPROVAL_AUDIT_SQL.split()):
            names=("audit_id","link_id","provider","entity_type","provider_entity_id","canonical_entity_id","approval_reason","recorded_at")
            self.description=[Column(x) for x in names]
            self.rows=[("a1","l1","sportmonks","league","8","sportmonks:8","manual review",None)]
        else:
            names=("link_id","provider","entity_type","provider_entity_id","canonical_entity_id","first_seen_at","last_seen_at","approval_audit_count","latest_approval_audit_at","approval_reasons")
            self.description=[Column(x) for x in names]
            self.rows=[("l1","sportmonks","league","8","sportmonks:8",None,None,1,None,["manual review"])]
    def fetchall(self): return self.rows

class Connection:
    def __init__(self): self.cur=Cursor()
    def cursor(self): return self.cur

class ExportTests(unittest.TestCase):
    def test_preserves_stored_ids_and_does_not_claim_two_person_review(self):
        conn=Connection()
        report=build_app_canonical_scope_export(conn,generated_at_utc="2026-12-02T12:00:00Z")
        self.assertEqual(report["leagues"][0]["league_id"],"sportmonks:8")
        self.assertEqual(report["seasons"][0]["season_id"],"sportmonks:28083")
        self.assertEqual(report["provider_entity_links"][0]["review_evidence_status"],"AUDIT_PRESENT_REVIEWER_IDENTITY_NOT_RECORDED")
        self.assertFalse(report["provider_entity_links"][0]["two_person_review_verified"])
        self.assertEqual(report["approval_audit"][0]["audit_id"], "a1")
        self.assertEqual(report["counts"]["approval_audit_rows"], 1)
        self.assertEqual(report["writes_performed"],0)
    def test_read_only_is_first_statement(self):
        conn=Connection()
        build_app_canonical_scope_export(conn,generated_at_utc="2026-12-02T12:00:00Z")
        self.assertEqual(conn.cur.statements[0],"SET TRANSACTION READ ONLY")
        self.assertEqual(len(conn.cur.statements),5)
    def test_naive_timestamp_rejected(self):
        with self.assertRaisesRegex(ValueError,"explicit UTC"):
            build_app_canonical_scope_export(Connection(),generated_at_utc="2026-12-02T12:00:00")
    def test_invalid_timestamp_rejected(self):
        with self.assertRaisesRegex(ValueError,"ISO-8601 UTC"):
            build_app_canonical_scope_export(Connection(),generated_at_utc="not-a-timeZ")

if __name__=="__main__": unittest.main()

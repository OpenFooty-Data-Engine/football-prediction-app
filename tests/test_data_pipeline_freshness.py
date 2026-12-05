"""Tests for read-only data-pipeline report freshness monitoring."""
import json, tempfile, unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from scripts.data_pipeline_freshness import assess_report_freshness, build_freshness_report, render_markdown

class DataPipelineFreshnessTests(unittest.TestCase):
    def setUp(self): self.now=datetime(2026,12,5,12,0,tzinfo=timezone.utc)
    def assess(self, report, limit=24):
        return assess_report_freshness(report,now=self.now,timestamp_fields=("run_at",),max_age_hours=limit)
    def test_fresh_timestamp(self): self.assertEqual(self.assess({"run_at":(self.now-timedelta(hours=2)).isoformat()})["status"],"fresh")
    def test_stale_timestamp(self): self.assertEqual(self.assess({"run_at":(self.now-timedelta(hours=25)).isoformat()})["status"],"stale")
    def test_missing_invalid_and_timezone_free_are_unknown(self):
        for report in (None,{},{"run_at":"not-a-time"},{"run_at":"2026-12-05T11:00:00"}):
            with self.subTest(report=report): self.assertEqual(self.assess(report)["status"],"unknown")
    def test_future_timestamp_invalid(self): self.assertEqual(self.assess({"run_at":(self.now+timedelta(minutes=1)).isoformat()})["status"],"invalid")
    def test_missing_file_unknown_and_no_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            report=build_freshness_report(Path(d),now=self.now,policies=({"name":"x","path":"missing.json","timestamp_fields":("run_at",),"max_age_hours":24},))
        self.assertEqual(report["overall_status"],"unknown"); self.assertEqual(report["safety"]["prediction_writes"],0)
    def test_source_is_read_only_and_report_renders(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); source=root/"source.json"; original={"run_at":self.now.isoformat(),"records":[1,2]}
            source.write_text(json.dumps(original),encoding="utf-8")
            report=build_freshness_report(root,now=self.now,policies=({"name":"x","path":"source.json","timestamp_fields":("run_at",),"max_age_hours":24},))
            self.assertEqual(json.loads(source.read_text(encoding="utf-8")),original)
        self.assertEqual(report["overall_status"],"fresh"); self.assertIn("read-only",render_markdown(report))
    def test_stale_source_makes_overall_stale(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"a.json").write_text(json.dumps({"at":self.now.isoformat()}))
            (root/"b.json").write_text(json.dumps({"at":(self.now-timedelta(days=3)).isoformat()}))
            report=build_freshness_report(root,now=self.now,policies=({"name":"a","path":"a.json","timestamp_fields":("at",),"max_age_hours":24},{"name":"b","path":"b.json","timestamp_fields":("at",),"max_age_hours":24}))
        self.assertEqual(report["overall_status"],"stale"); self.assertEqual(report["stale_sources"],1)

if __name__=="__main__": unittest.main()

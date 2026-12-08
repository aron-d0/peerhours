"""Stage 6, Serve: publish the up-to-date hours report the pages and coordinator use."""

import json
from datetime import datetime

from pipeline.stage import PipelineStage
from services.hours_service import summaries


class ServeStage(PipelineStage):
    name = "Serve"
    description = "Rebuild the tutors' hours report (data/processed/hours_report.json) shown on the dashboards."

    def process(self, records):
        report = [summary.to_dict() for summary in summaries(self.context.conn)]
        out_dir = self.context.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {"generated_at": datetime.now().isoformat(timespec="seconds"), "tutors": report}
        (out_dir / "hours_report.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        with_tier = sum(1 for item in report if item["tier"])
        self.result.message = f"Report for {len(report)} tutors; {with_tier} have a certificate tier."
        return report

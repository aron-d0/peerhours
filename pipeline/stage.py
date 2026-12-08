"""The parent class every pipeline stage inherits from.

PipelineStage.run() is the same for every stage: time it, count what
went in and out, catch a failure, and write down the result. Only
process() differs, and each stage overrides it with its own work.
"""

import time
from dataclasses import dataclass, field

from errors import PipelineError, RowRejected


@dataclass
class StageResult:
    name: str
    status: str = "pending"  # pending -> done | failed | skipped
    records_in: int = 0
    records_out: int = 0
    errors: int = 0
    duration_ms: int = 0
    message: str = ""


@dataclass
class PipelineContext:
    """What the stages share during one run."""

    conn: object
    csv_path: object
    processed_dir: object
    holidays: dict = field(default_factory=dict)  # "YYYY-MM-DD" -> holiday name
    holiday_source: str = ""
    rejections: list = field(default_factory=list)  # [(row number, stage, reason)]
    totals: dict = field(default_factory=dict)  # tutor id -> minutes in this file (Process)
    tier_preview: dict = field(default_factory=dict)


class PipelineStage:
    name = "Stage"
    description = ""

    def __init__(self, context):
        self.context = context
        self.result = StageResult(self.name)
        self.__started_at = None  # private: only run() reads the clock

    def process(self, records):
        """Do this stage's work and return the records for the next stage."""
        raise NotImplementedError(f"{type(self).__name__} must define process()")

    def reject(self, error):
        """Record one bad row (a RowRejected) so the run log can show the reason."""
        self.context.rejections.append((error.row_number, self.name, error.reason))
        self.result.errors += 1

    def run(self, records):
        self.result.records_in = len(records)
        self.__started_at = time.perf_counter()
        try:
            output = self.process(records)
        except PipelineError as error:
            self.result.status = "failed"
            self.result.message = str(error)
            raise
        else:
            self.result.status = "done"
            self.result.records_out = len(output)
            return output
        finally:
            # Runs whether the stage worked or failed, so the page always shows a time.
            self.result.duration_ms = round((time.perf_counter() - self.__started_at) * 1000)


class RowCheckingStage(PipelineStage):
    """A stage that looks at rows one by one and drops the bad ones.

    Child classes override check_row(); a row that raises RowRejected is
    logged with its reason and left out. One bad row never stops the run.
    """

    def check_row(self, row):
        raise NotImplementedError

    def process(self, records):
        kept = []
        for row in records:
            try:
                result = self.check_row(row)
            except RowRejected as error:
                self.reject(error)
                continue
            kept.append(result)
        self.result.message = f"{len(kept)} kept, {self.result.errors} rejected."
        return kept

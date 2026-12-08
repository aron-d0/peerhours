"""Stage 1, Acquire: read the paper-logbook CSV and fetch the holiday calendar."""

import csv

from errors import PipelineError
from pipeline.stage import PipelineStage
from services.holidays import holidays_for

EXPECTED_COLUMNS = ("tutor_email", "tutee_email", "subject_code", "session_date", "start_time", "end_time", "tutee_signed", "notes")


class AcquireStage(PipelineStage):
    name = "Acquire"
    description = "Read the typed-up paper session logs (CSV) and the PH holiday list (Nager.Date API)."

    def process(self, records):
        path = self.context.csv_path
        try:
            with open(path, newline="", encoding="utf-8-sig") as handle:  # -sig: Excel adds an invisible BOM
                reader = csv.DictReader(handle)
                missing = [column for column in EXPECTED_COLUMNS if column not in (reader.fieldnames or [])]
                if missing:
                    raise PipelineError(f"The CSV is missing column(s): {', '.join(missing)}.")
                rows = []
                # Row 1 is the header, so the first data row is row 2: the
                # same number someone sees when they open the file in Excel.
                for row_number, row in enumerate(reader, start=2):
                    row["_row"] = row_number
                    rows.append(row)
        except FileNotFoundError as error:
            raise PipelineError(f"The input file {path} was not found.") from error
        except UnicodeDecodeError as error:
            raise PipelineError("The CSV isn't UTF-8 text. Save it from Excel as 'CSV UTF-8'.") from error

        # The holiday list is needed by Validate. Every year that appears in
        # the file is fetched once (a set removes repeats).
        years = {row["session_date"].strip()[:4] for row in rows if row.get("session_date", "").strip()[:4].isdigit()}
        sources = set()
        for year in sorted(years):
            source, holidays = holidays_for(int(year))
            sources.add(source)
            for holiday in holidays:
                self.context.holidays[holiday["date"]] = holiday["name"]
        self.context.holiday_source = "fallback" if "fallback" in sources else "api"
        if "fallback" in sources:
            self.result.message = "Holiday API unavailable: used fixed-date holidays only."
        else:
            self.result.message = f"{len(rows)} rows read; holidays for {', '.join(sorted(years)) or 'no years'} from Nager.Date."
        return rows


"""D-04: Bill data quality statistics."""

import csv
from collections import defaultdict
from datetime import date
from pathlib import Path

from sqlalchemy import select

from billtrack.config import Settings
from billtrack.db import make_engine
from billtrack.models import Bill
from billtrack.normalize import parse_date

CSV_PATH = Path("docs/d04_data_quality.csv")

FIELDS = (
    "bill_id",
    "bill_no",
    "id_prefix",
    "era",
    "name",
    "committee",
    "proposer_kind",
    "proposer",
    "proc_result",
    "summary_text",
)

DATE_FIELDS = ("proposed_on", "promulgated_on")

RAW_DATE_FIELDS = {
    "proposed_on": ("PPSL_DT", "PROPOSE_DT"),
    "promulgated_on": ("PROM_DT",),
}

ASSEMBLY_START_DATE = date(2024, 5, 30)


def calculate_stats(rows, reference_date=None):
    """Calculate duplicate, missing and date anomaly statistics."""

    if reference_date is None:
        reference_date = date.today()

    total = len(rows)

    duplicate_groups = defaultdict(list)
    null_counts = defaultdict(int)
    whitespace_counts = defaultdict(int)
    invalid_dates = defaultdict(list)
    null_dates = defaultdict(int)

    date_anomalies = {
        "promulgated_before_proposed": [],
        "proposed_before_assembly_start": [],
        "dates_after_reference": [],
    }

    for row in rows:
        bill_no = row["bill_no"]
        duplicate_groups[(row["era"], bill_no)].append(row)

        for field in FIELDS:
            value = row.get(field)

            if value is None:
                null_counts[field] += 1
            elif isinstance(value, str) and not value.strip():
                whitespace_counts[field] += 1

        raw = row.get("raw") or {}
        parsed_dates = {}

        for field in DATE_FIELDS:
            value = row.get(field)

            if value is None:
                null_dates[field] += 1

            raw_value = None
            raw_field = None

            for candidate in RAW_DATE_FIELDS[field]:
                candidate_value = raw.get(candidate)

                if candidate_value is not None and str(candidate_value).strip():
                    raw_value = candidate_value
                    raw_field = candidate
                    break

            if raw_value is None:
                parsed_dates[field] = None
                continue

            parsed = parse_date(raw_value)

            if parsed is None:
                invalid_dates[field].append({
                    "bill_id": row["bill_id"],
                    "bill_no": bill_no,
                    "raw_field": raw_field,
                    "value": raw_value,
                })
                parsed_dates[field] = None
                continue

            parsed_dates[field] = parsed

            if parsed > reference_date:
                date_anomalies["dates_after_reference"].append({
                    "bill_id": row["bill_id"],
                    "bill_no": bill_no,
                    "field": field,
                    "value": parsed.isoformat(),
                })

        proposed = parsed_dates.get("proposed_on")
        promulgated = parsed_dates.get("promulgated_on")

        if proposed is not None and proposed < ASSEMBLY_START_DATE:
            date_anomalies["proposed_before_assembly_start"].append({
                "bill_id": row["bill_id"],
                "bill_no": bill_no,
                "value": proposed.isoformat(),
            })

        if (
            proposed is not None
            and promulgated is not None
            and promulgated < proposed
        ):
            date_anomalies["promulgated_before_proposed"].append({
                "bill_id": row["bill_id"],
                "bill_no": bill_no,
                "proposed_on": proposed.isoformat(),
                "promulgated_on": promulgated.isoformat(),
            })

    duplicates = {
        key: group
        for key, group in duplicate_groups.items()
        if len(group) > 1
    }

    prefix_pairs = sum(
        1
        for group in duplicates.values()
        if {"PRC", "GOV"}.issubset(
            {row["id_prefix"] for row in group}
        )
    )

    return {
        "total": total,
        "duplicate_groups": len(duplicates),
        "duplicate_records": sum(
            len(group) for group in duplicates.values()
        ),
        "prc_gov_pairs": prefix_pairs,
        "null_counts": dict(null_counts),
        "whitespace_counts": dict(whitespace_counts),
        "null_dates": dict(null_dates),
        "invalid_dates": dict(invalid_dates),
        "date_anomalies": date_anomalies,
        "duplicate_details": duplicates,
        "reference_date": reference_date,
    }


def main():
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)

    with engine.connect() as conn:
        rows = conn.execute(
            select(
                Bill.bill_id,
                Bill.bill_no,
                Bill.id_prefix,
                Bill.era,
                Bill.name,
                Bill.committee,
                Bill.proposer_kind,
                Bill.proposer,
                Bill.proposed_on,
                Bill.promulgated_on,
                Bill.proc_result,
                Bill.summary_text,
                Bill.raw,
            ).where(Bill.era == settings.era)
        ).mappings().all()

    stats = calculate_stats(rows)

    print("\nD-04 Data Quality Report")
    print("-" * 45)
    print(f"Era: {settings.era}")
    print(f"Reference date (report run): {stats['reference_date']}")
    print(f"Total bills: {stats['total']}")
    print(f"Duplicate BILL_NO groups: {stats['duplicate_groups']}")
    print(f"Duplicate records: {stats['duplicate_records']}")
    print(f"PRC/GOV pairs: {stats['prc_gov_pairs']}")

    print("\nNULL values:")
    for field, count in stats["null_counts"].items():
        print(f"{field}: {count}")

    print("\nNULL dates:")
    for field, count in stats["null_dates"].items():
        print(f"{field}: {count}")

    print("\nWhitespace-only values:")
    for field, count in stats["whitespace_counts"].items():
        print(f"{field}: {count}")

    print("\nInvalid raw dates:")
    for field, details in stats["invalid_dates"].items():
        print(f"{field}: {len(details)}")
        for detail in details:
            print(f"  {detail}")

    print("\nDate anomalies:")
    for anomaly, details in stats["date_anomalies"].items():
        print(f"{anomaly}: {len(details)}")
        for detail in details:
            print(f"  {detail}")

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)

    with CSV_PATH.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.writer(file)

        writer.writerow(["Metric", "Field", "Count", "Details"])

        writer.writerow([
            "Reference date",
            "report_run",
            stats["reference_date"].isoformat(),
            "",
        ])

        writer.writerow([
            "Total bills", "ALL", stats["total"], ""
        ])

        writer.writerow([
            "Duplicate groups",
            "BILL_NO",
            stats["duplicate_groups"],
            "",
        ])

        writer.writerow([
            "Duplicate records",
            "BILL_NO",
            stats["duplicate_records"],
            "",
        ])

        writer.writerow([
            "PRC/GOV pairs",
            "BILL_NO",
            stats["prc_gov_pairs"],
            "",
        ])

        for field, count in stats["null_counts"].items():
            writer.writerow(["NULL", field, count, ""])

        for field, count in stats["null_dates"].items():
            writer.writerow(["NULL date", field, count, ""])

        for field, count in stats["whitespace_counts"].items():
            writer.writerow([
                "Whitespace-only", field, count, ""
            ])

        for field, details in stats["invalid_dates"].items():
            writer.writerow([
                "Invalid raw date", field, len(details), ""
            ])

            for detail in details:
                writer.writerow([
                    "Invalid raw date detail",
                    field,
                    1,
                    (
                        f"bill_id={detail['bill_id']}; "
                        f"bill_no={detail['bill_no']}; "
                        f"raw_field={detail['raw_field']}; "
                        f"value={detail['value']}"
                    ),
                ])

        for anomaly, details in stats["date_anomalies"].items():
            writer.writerow([
                "Date anomaly", anomaly, len(details), ""
            ])

            for detail in details:
                writer.writerow([
                    "Date anomaly detail",
                    anomaly,
                    1,
                    str(detail),
                ])

        for (era, bill_no), group in stats["duplicate_details"].items():
            for record in group:
                writer.writerow([
                    "Duplicate detail",
                    "BILL_NO",
                    len(group),
                    (
                        f"era={era}; "
                        f"bill_no={bill_no}; "
                        f"bill_id={record['bill_id']}; "
                        f"id_prefix={record['id_prefix']}; "
                        f"name={record['name']}"
                    ),
                ])

    print(f"\nCSV saved: {CSV_PATH}")


if __name__ == "__main__":
    main()

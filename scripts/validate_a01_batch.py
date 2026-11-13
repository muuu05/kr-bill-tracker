"""Evaluate A-01 model responses against saved bill source texts."""

import argparse
import json
from pathlib import Path

from billtrack.ai_output import validate_ai_output


def read_jsonl(path):
    records = []
    with path.open(encoding="utf-8-sig") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{path}:{line_number}: invalid JSONL"
                ) from exc
    return records


def evaluate(inputs_path, responses_path, expected=10):
    inputs = read_jsonl(inputs_path)

    if len(inputs) != expected:
        raise ValueError(f"Expected exactly {expected} validation inputs")

    input_map = {str(row["bill_no"]): row for row in inputs}

    if len(input_map) != len(inputs):
        raise ValueError("Duplicate bill numbers in inputs")

    if not responses_path.exists():
        print("STATUS: NOT EVALUATED")
        print("REASON: Model responses file is missing")
        print("EXPECTED:", len(inputs))
        return

    responses = read_jsonl(responses_path)
    response_map = {}

    for row in responses:
        bill_no = str(row["bill_no"])
        if bill_no not in input_map:
            raise ValueError(f"Unexpected bill: {bill_no}")
        if bill_no in response_map:
            raise ValueError(f"Duplicate response: {bill_no}")
        response_map[bill_no] = row

    if set(response_map) != set(input_map):
        print("STATUS: INCOMPLETE")
        print("EXPECTED:", len(input_map))
        print("RECEIVED:", len(response_map))
        print("MISSING:", sorted(set(input_map) - set(response_map)))
        return

    success = 0
    total_groups = 0
    dropped_groups = 0

    for bill_no, source in input_map.items():
        row = response_map[bill_no]
        raw = row.get("raw_response")

        if not isinstance(raw, str):
            print(f"FAIL {bill_no}: missing raw_response")
            continue

        try:
            original = json.loads(raw)

            _, dropped = validate_ai_output(
                raw,
                source["summary_text"],
            )

            groups = original["affected_groups"]
            total_groups += len(groups)
            success += 1
            dropped_groups += dropped
            print(f"PASS {bill_no}: dropped={dropped}")

        except (ValueError, TypeError, AttributeError) as exc:
            print(f"FAIL {bill_no}: {exc}")

    print()
    print("STATUS: EVALUATED")
    print("TOTAL BILLS:", len(inputs))
    print("TECH BILLS:", sum(
        row.get("sample_group") == "TECH" for row in inputs
    ))
    print("JSON/SCHEMA SUCCESS:", f"{success}/{len(inputs)}")
    print("SUCCESS RATE:", f"{success / len(inputs):.1%}")

    if total_groups:
        print("CITATION DISCARD:", f"{dropped_groups}/{total_groups}")
        print("DISCARD RATE:", f"{dropped_groups / total_groups:.1%}")
    else:
        print("CITATION DISCARD RATE: N/A")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--inputs",
        type=Path,
        default=Path("docs/evidence/A-01_validation_inputs.jsonl"),
    )
    parser.add_argument(
        "--responses",
        type=Path,
        default=Path("docs/evidence/A-01_validation_responses.jsonl"),
    )
    parser.add_argument("--expected", type=int, default=10)
    args = parser.parse_args()
    evaluate(args.inputs, args.responses, expected=args.expected)


if __name__ == "__main__":
    main()

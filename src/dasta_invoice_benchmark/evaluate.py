"""Measure case-level alerts and exact matches against a separate answer key."""

import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

from .compare import compare, totals_differ

IDS = tuple(f"E27-{n:03d}" for n in range(1, 361))
FILES = {"invoice": "invoice.xml", "order": "order.json", "history": "history.json"}
LABEL = re.compile(r"duplicate|(?:unit|quantity|price|allowance|line_net):(?:10|20)")


def _records(path, field):
    records = {}
    with Path(path).open(encoding="utf-8") as file:
        for index, line in enumerate(file, 1):
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("case_id") not in IDS:
                raise ValueError(f"Unknown case on line {index}")
            case_id = row["case_id"]
            if case_id in records:
                raise ValueError(f"Duplicate row for {case_id}")
            labels = row.get(field)
            if (
                not isinstance(labels, list)
                or any(
                    not isinstance(label, str) or not LABEL.fullmatch(label)
                    for label in labels
                )
                or len(set(labels)) != len(labels)
            ):
                raise ValueError(f"Invalid {field} for {case_id}")
            records[case_id] = row
    if len(records) != len(IDS):
        raise ValueError(f"Expected {len(IDS)} unique cases, got {len(records)}")
    return records


def _inputs(directory, key=None):
    with ZipFile(Path(directory) / "fixtures.zip") as archive:
        paths = {f"{case_id}/{name}" for case_id in IDS for name in FILES.values()}
        if len(archive.namelist()) != len(paths) or set(archive.namelist()) != paths:
            raise ValueError("Missing, repeated or unexpected ZIP members")
        for case_id in IDS:
            documents = {}
            for field, name in FILES.items():
                path = f"{case_id}/{name}"
                if archive.getinfo(path).file_size > 100_000:
                    raise ValueError(f"Oversized member {path}")
                content = archive.read(path)
                if key is not None:
                    row = key[case_id]
                    if (
                        row[field] != path
                        or row[field + "_sha256"] != hashlib.sha256(content).hexdigest()
                    ):
                        raise ValueError(f"Path or SHA-256 mismatch for {path}")
                documents[field] = (
                    content if field == "invoice" else json.loads(content)
                )
            yield case_id, documents


def predict(directory: str | Path):
    """Yield predictions using fixtures.zip alone, with no manifest or results."""
    for case_id, documents in _inputs(directory):
        yield {"case_id": case_id, "findings": compare(**documents)}


def _metrics(key, alerts, findings=None):
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    groups = {}
    wrong = []
    for case_id in IDS:
        expected = key[case_id]["expected"]
        scenario = key[case_id]["scenario"]
        group = groups.setdefault(
            scenario, {"cases": 0, "expected_alerts": 0, "alerts": 0}
        )
        group["cases"] += 1
        group["expected_alerts"] += bool(expected)
        group["alerts"] += alerts[case_id]
        status = ("t" if alerts[case_id] == bool(expected) else "f") + (
            "p" if alerts[case_id] else "n"
        )
        counts[status] += 1
        if findings is not None and sorted(expected) != sorted(findings[case_id]):
            wrong.append(case_id)
    tp = counts["tp"]

    def ratio(a, b):
        return round(a / b, 6) if b else None

    metrics = {
        "cases": len(IDS),
        "confusion": counts,
        "accuracy": ratio(tp + counts["tn"], len(IDS)),
        "precision": ratio(tp, tp + counts["fp"]),
        "recall": ratio(tp, tp + counts["fn"]),
        "by_scenario": groups,
    }
    if findings is not None:
        metrics["exact_matches"] = len(IDS) - len(wrong)
        metrics["finding_mismatches"] = wrong
    return metrics


def score(directory: str | Path, predictions: str | Path) -> dict:
    """Score one JSONL prediction file against cases.jsonl, joining by case ID."""
    key = _records(Path(directory) / "cases.jsonl", "expected")
    rows = _records(predictions, "findings")
    findings = {case_id: row["findings"] for case_id, row in rows.items()}
    return _metrics(key, {k: bool(v) for k, v in findings.items()}, findings)


def evaluate(directory: str | Path) -> dict:
    """Verify all 1,080 member hashes and score both methods from source documents."""
    key = _records(Path(directory) / "cases.jsonl", "expected")
    baseline, findings = {}, {}
    observations = []
    for case_id, documents in _inputs(directory, key):
        baseline[case_id] = totals_differ(documents["invoice"], documents["order"])
        findings[case_id] = compare(**documents)
        observations.append(
            {
                "case_id": case_id,
                "totals_differ": baseline[case_id],
                "findings": findings[case_id],
            }
        )
    alerts = {k: bool(v) for k, v in findings.items()}
    return {
        "edition": "2027",
        "members_verified": len(IDS) * len(FILES),
        "net_total_baseline": _metrics(key, baseline),
        "three_way": _metrics(key, alerts, findings),
        "observations": observations,
    }

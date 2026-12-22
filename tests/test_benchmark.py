"""Integration, mutation and independent arithmetic checks using only the stdlib."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from dasta_invoice_benchmark import (
    compare,
    evaluate,
    generate,
    predict,
    score,
    totals_differ,
)


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.directory = generate(cls.root / "source")
        cls.manifest = cls.directory / "cases.jsonl"
        cls.rows = [json.loads(row) for row in cls.manifest.read_text().splitlines()]
        cls.archive = cls.directory / "fixtures.zip"
        cls.predictions = list(predict(cls.directory))

    def documents(self, case_id):
        with ZipFile(self.archive) as source:
            return (
                source.read(case_id + "/invoice.xml"),
                json.loads(source.read(case_id + "/order.json")),
                json.loads(source.read(case_id + "/history.json")),
            )

    def save(self, rows):
        path = self.root / "predictions.jsonl"
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )
        return path

    def test_matrix(self):
        groups = Counter(row["scenario"] for row in self.rows)
        self.assertEqual(len(groups), 12)
        self.assertEqual(set(groups.values()), {30})
        pairs = {(r["basket"], r["scenario"]) for r in self.rows}
        self.assertEqual(pairs, {(n, s) for n in range(1, 31) for s in groups})
        self.assertEqual(len({r["invoice_sha256"] for r in self.rows}), 360)
        self.assertEqual(sum(not r["expected"] for r in self.rows), 120)

    def test_generation_is_byte_stable_and_never_overwrites(self):
        fresh = generate(self.root / "second")
        for path in (self.manifest, self.archive):
            self.assertEqual(path.read_bytes(), (fresh / path.name).read_bytes())
        with self.assertRaises(FileExistsError):
            generate(fresh)

    def test_evaluate(self):
        report = evaluate(self.directory)
        self.assertEqual(report["members_verified"], 1080)
        self.assertEqual(
            report["net_total_baseline"]["confusion"],
            {"tp": 90, "fp": 90, "fn": 150, "tn": 30},
        )
        self.assertEqual(report["three_way"]["exact_matches"], 360)
        self.assertEqual(
            report["three_way"]["confusion"], {"tp": 240, "fp": 0, "fn": 0, "tn": 120}
        )

    def test_header_totals_and_independent_fraction_arithmetic(self):
        # A third implementation. Parse exact fractions and floor(x + 1/2) for cents.
        count = wrong = 0
        with ZipFile(self.archive) as archive:
            for row in self.rows:
                root = ET.fromstring(archive.read(row["invoice"]))
                order = json.loads(archive.read(row["order"]))

                def cents(value):
                    return (100 * value + Fraction(1, 2)) // 1

                total = sum(
                    cents(
                        Fraction(item["unit_price"]) * item["ordered"]
                        - Fraction(item["fixed_discount"])
                    )
                    for item in order["lines"]
                )
                self.assertEqual(total, Fraction(order["net_total"]) * 100)
                actual = 0
                for line in root.findall("{*}InvoiceLine"):
                    count += 1
                    net = Fraction(line.findtext("{*}LineExtensionAmount")) * 100
                    actual += net
                    discount = Fraction(
                        line.findtext("{*}AllowanceCharge/{*}Amount", "0")
                    )
                    per_base = Fraction(line.findtext("{*}Price/{*}PriceAmount"))
                    base = int(line.findtext("{*}Price/{*}BaseQuantity"))
                    quantity = int(line.findtext("{*}InvoicedQuantity"))
                    expected = cents(per_base * quantity / base - discount)
                    self.assertIn(expected - net, (0, 1))
                    if expected != net:
                        wrong += 1
                        self.assertEqual(row["scenario"], "half_cent_down")
                self.assertEqual(len(root.findall("{*}InvoiceLine")), 2)
                for tag in (
                    "TaxExclusiveAmount",
                    "PayableAmount",
                    "LineExtensionAmount",
                ):
                    self.assertEqual(
                        actual,
                        100
                        * Fraction(root.findtext("{*}LegalMonetaryTotal/{*}" + tag)),
                    )
        self.assertEqual((count, wrong), (720, 30))

    def test_predict_without_answer_key(self):
        directory = self.root / "blind"
        directory.mkdir()
        shutil.copy(self.archive, directory)
        self.assertEqual(list(predict(directory)), self.predictions)

    def test_evaluate_detects_wrong_key_instead_of_copying_it(self):
        directory = self.root / "changed-key"
        directory.mkdir()
        shutil.copy(self.archive, directory)
        rows = [dict(row) for row in self.rows]
        rows[0]["expected"] = [] if rows[0]["expected"] else ["duplicate"]
        shutil.copy(self.save(rows), directory / self.manifest.name)
        self.assertEqual(
            evaluate(directory)["three_way"]["finding_mismatches"], ["E27-001"]
        )

    def test_manifest_digest_mismatch_fails(self):
        directory = self.root / "changed-digest"
        directory.mkdir()
        shutil.copy(self.archive, directory)
        rows = [dict(row) for row in self.rows]
        rows[0]["history_sha256"] = "0" * 64
        shutil.copy(self.save(rows), directory / self.manifest.name)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            evaluate(directory)

    def test_incomplete_archive_fails(self):
        directory = self.root / "missing-file"
        directory.mkdir()
        with ZipFile(directory / self.archive.name, "w") as archive:
            archive.writestr("E27-001/invoice.xml", self.documents("E27-001")[0])
        with self.assertRaisesRegex(ValueError, "ZIP members"):
            list(predict(directory))

    def test_return_and_control(self):
        xml, order, history = self.documents("E27-219")
        self.assertFalse(totals_differ(xml, order))
        self.assertEqual(compare(xml, order, history), ["quantity:20"])
        self.assertEqual(history["movements"].pop()["quantity"], -8)
        self.assertEqual(compare(xml, order, history), [])
        xml, order, history = self.documents("E27-106")
        self.assertTrue(totals_differ(xml, order))
        self.assertEqual(compare(xml, order, history), [])
        history["previously_billed"]["20"] += 1
        self.assertEqual(compare(xml, order, history), ["quantity:20"])

    def test_duplicate_key_requires_supplier_and_number(self):
        xml, order, history = self.documents("E27-080")
        self.assertEqual(compare(xml, order, history), ["duplicate"])
        history["posted_keys"][1]["supplier_id"] = "OTHER"
        self.assertEqual(compare(xml, order, history), [])

    def test_rounding_and_base_price(self):
        xml, order, history = self.documents("E27-258")
        self.assertEqual(compare(xml, order, history), ["line_net:20"])
        corrected = xml.replace(b">58.49<", b">58.50<")
        self.assertEqual(compare(corrected, order, history), [])
        order["lines"][1]["unit_price"] = "1.896"
        self.assertEqual(compare(corrected, order, history), ["price:20"])
        order["lines"][1]["fixed_discount"] = "0.00"
        self.assertEqual(
            compare(corrected, order, history), ["allowance:20", "price:20"]
        )

    def test_unit_mismatch_avoids_quantity_and_price_comparisons(self):
        xml, order, history = self.documents("E27-042")
        history["previously_billed"]["20"] = 1
        order["lines"][1]["unit_price"] = "9.50"
        self.assertEqual(compare(xml, order, history), ["unit:20"])

    def test_unmatched_and_malformed_inputs(self):
        xml, order, history = self.documents("E27-346")
        for mutated in (
            b"<invalid>",
            xml.replace(b">20</cbc:LineID>", b">10</cbc:LineID>"),
            xml.replace(b">10</cbc:BaseQuantity>", b">0</cbc:BaseQuantity>"),
            xml.replace(b"EUR", b"USD"),
        ):
            with self.assertRaises(ValueError):
                compare(mutated, order, history)
        del history["previously_billed"]["20"]
        with self.assertRaises(ValueError):
            compare(xml, order, history)

    def test_score_joins_by_id_and_separates_detection_from_diagnosis(self):
        rows = [dict(row) for row in reversed(self.predictions)]
        self.assertEqual(score(self.directory, self.save(rows))["exact_matches"], 360)
        next(r for r in rows if r["case_id"] == "E27-219")["findings"] = ["quantity:10"]
        report = score(self.directory, self.save(rows))
        self.assertEqual(report["accuracy"], 1.0)
        self.assertEqual(report["exact_matches"], 359)
        self.assertEqual(report["finding_mismatches"], ["E27-219"])

    def test_no_alerts_has_undefined_precision(self):
        rows = [dict(row, findings=[]) for row in self.predictions]
        report = score(self.directory, self.save(rows))
        self.assertIsNone(report["precision"])
        self.assertEqual(report["recall"], 0)

    def test_score_rejects_incomplete_duplicate_and_invalid_predictions(self):
        rows = self.predictions
        for invalid in (
            rows[1:],
            rows + rows[:1],
            [dict(rows[0], case_id="other"), *rows[1:]],
            [dict(rows[0], findings=["unknown"]), *rows[1:]],
            [dict(rows[0], findings=["duplicate", "duplicate"]), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                score(self.directory, self.save(invalid))

    def test_cli_round_trip(self):
        directory = self.root / "cli"
        command = [sys.executable, "-m", "dasta_invoice_benchmark"]

        def run(action, *args):
            return subprocess.check_output(
                [*command, action, directory, *args], text=True
            )

        run("generate")
        results = json.loads((directory / "results.json").read_bytes())
        self.assertEqual(json.loads(run("evaluate")), results)
        path = self.root / "cli-predictions.jsonl"
        path.write_text(run("predict"), encoding="utf-8")
        self.assertEqual(json.loads(run("score", path)), results["three_way"])


if __name__ == "__main__":
    unittest.main()

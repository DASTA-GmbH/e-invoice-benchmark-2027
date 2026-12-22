# DASTA E-Invoice Benchmark 2027

**Python distribution** · `dasta-invoice-benchmark` for Python 3.10 or later. [Source files and examples](https://github.com/DASTA-GmbH/e-invoice-benchmark-2027) · [Tested GitHub release](https://github.com/DASTA-GmbH/e-invoice-benchmark-2027/releases/tag/v0.1.0). Run the repository commands below from a checkout.

[Deutsch](https://github.com/DASTA-GmbH/e-invoice-benchmark-2027/blob/main/README.de.md) · [Download the fixtures and measurements](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-benchmark-2027) · [Worked example](https://www.dasta-gmbh.de/en/insights/e-invoice-benchmark-2027/)

**Can an invoice for the agreed amount still bill eight units too many?** In case `E27-219` both the purchase order and the invoice show EUR 97.45 net. Order line 20 is for 31 sealing rings. The warehouse recorded two deliveries of 15 and 16 and a return of eight. The invoice bills 31. The matching rule allows at most 23. In the paired control `E27-106` the supplier bills 23 and the invoice is EUR 82.29. Checking for equal totals alone misses the first discrepancy and flags the control.

Use these 360 synthetic cases to test an accounts payable workflow or teach three-way matching. The 2027 edition adds orders and stock movements to structured invoices. The separate [E-Invoice Consistency 100](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-consistency-100) exercise compares a PDF page with its embedded XML. The two sets measure different tasks.

## Run locally

From the repository root with Python 3.10+ and a fresh virtual environment, run the following. The example uses a POSIX shell. Building the package may fetch setuptools. The installed library needs only Python's standard library. Generation, comparison and scoring work offline.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
python -m unittest discover -s tests -v
dasta-invoice-benchmark generate generated
dasta-invoice-benchmark evaluate generated > evaluated.json
cmp generated/results.json evaluated.json
dasta-invoice-benchmark predict generated > predictions.jsonl
dasta-invoice-benchmark score generated predictions.jsonl
```

`generate` requires a new output directory. Alternatively, place `fixtures.zip` and `cases.jsonl` from the dataset in `generated/` and start at `evaluate`. Compare your report with the downloaded `results.json`. No extraction is needed. The CLI is also available as `python -m dasta_invoice_benchmark`.

## Use one case in Python

```python
import json
from zipfile import ZipFile
from dasta_invoice_benchmark import compare, totals_differ

with ZipFile("generated/fixtures.zip") as archive:
    xml = archive.read("E27-219/invoice.xml")
    order = json.loads(archive.read("E27-219/order.json"))
    history = json.loads(archive.read("E27-219/history.json"))

assert totals_differ(xml, order) is False
assert compare(xml, order, history) == ["quantity:20"]
```

`compare` accepts UTF-8 bytes and two decoded JSON objects. It returns sorted findings. Unknown line references, incompatible order IDs and unsupported movements raise `ValueError`. Use trusted examples from this format only. The reader covers a narrow subset and may ignore other invoice fields.

The Python function `generate(directory)` creates the ZIP and answer key. The CLI additionally saves `evaluate(directory)` as `results.json`. `predict(directory)` yields one dictionary per case from the ZIP alone. `score(directory, predictions_path)` checks a JSONL submission against the answer key. Both scoring functions return dictionaries.

## What to compare

Each of 30 baskets has 12 variants, each with a fresh invoice and order identifier. The two order lines can appear in either sequence in the XML. Match `OrderLineReference/LineID` to `line_id`, then check the seller's item identifier. The line number in a finding always refers to the order. The table uses basket 8, where the target is line 20. Odd baskets target line 10.

| Case | Scenario | What changed | Expected |
|---|---|---|---|
| E27-346 | full | All ordered units received and billed | [] |
| E27-089 | partial_ok | Bill only units delivered so far | [] |
| E27-106 | return_ok | Deduct returned units | [] |
| E27-304 | prior_ok | Deduct units billed earlier | [] |
| E27-129 | partial_excess | Bill the full order after partial delivery | quantity:20 |
| E27-219 | return_excess | Ignore a return | quantity:20 |
| E27-287 | prior_excess | Bill previously invoiced units again | quantity:20 |
| E27-042 | unit_changed | Change the unit without a conversion rule | unit:20 |
| E27-292 | price_changed | Raise the agreed price | price:20 |
| E27-348 | discount_missing | Omit a fixed discount | allowance:20 |
| E27-258 | half_cent_down | Round an exact half cent down | line_net:20 |
| E27-080 | already_posted | Reuse a posted supplier and invoice number pair | duplicate |

The following rules define this exercise. They are choices for a controlled comparison.

* `order.json` contains `order_id`, `supplier_id`, `currency`, the full `net_total` and two `lines` with `line_id`, `sku`, `unit`, `ordered`, `unit_price` and `fixed_discount`. Monetary values are EUR strings. A single fixed line discount applies in full to the current bill even for a partial quantity.
* `history.json` belongs to the same `order_id`. Sum signed integer `quantity` values in `movements` per `line_id` and `unit`. Negative values represent returns. Subtract the line's `previously_billed` quantity. Flag quantities above that remainder. A different unit blocks the quantity and unit-price checks. No conversion factors are inferred.
* The separate `posted_keys` index covers supplier invoice numbers across orders. Only an exact `supplier_id` and `invoice_id` pair triggers `duplicate`. The same number from another supplier is a control. This index supplies no amounts for the line calculation.
* `invoice.xml` uses UBL Invoice 2.1 with two lines. Compare `PriceAmount` against the agreed unit price times `BaseQuantity` (1 or 10). Compare the fixed `AllowanceCharge/Amount` with the order, using zero if absent.
* Independently recompute the invoice line net as quantity × invoice price ÷ base quantity minus the invoice discount. Round once to cents, half up. In `E27-258`, 31 × 18.950 ÷ 10 − 0.25 gives 58.495. The expected EUR 58.50 exceeds the recorded EUR 58.49 by one cent. Recomputing from invoice values avoids counting a price change again as faulty arithmetic.

## Score another implementation

Give your program only `fixtures.zip`. Withhold `cases.jsonl` (paths, SHA-256 values, basket, scenario and expected findings) and `results.json` (observations and aggregates). Emit exactly 360 JSONL records with unique IDs. For example, two records would be

```jsonl
{"case_id":"E27-219","findings":["quantity:20"]}
{"case_id":"E27-106","findings":[]}
```

Run `dasta-invoice-benchmark score generated your-predictions.jsonl`. A nonempty list means an alert. The scorer joins rows by ID and rejects missing, duplicate or unknown IDs, repeated findings and codes outside the table (line 10 or 20). A wrong line still counts as a detected alert but fails the exact comparison. `finding_mismatches` lists those cases whose full sets of findings differ.

## Measured results for v0.1.0

| Method | True alerts | False alerts | Missed | Correctly clear | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Full order net differs from invoice TaxExclusiveAmount | 90 | 90 | 150 | 30 | 50% | 37.5% |
| Reference three-way match including posted keys | 240 | 0 | 0 | 120 | 100% | 100% |

Precision divides true alerts by all alerts. Recall divides true alerts by the 240 cases with an expected finding. Accuracy divides all correct alert decisions by 360. Undefined ratios are `null`. The reference matched all 360 expected finding sets. The total check only emits a yes/no decision. It missed all unit changes, duplicates and quantity overruns. Its 90 false alerts cover the three controls with reduced quantities.

The generator specifies the answer key by scenario and calculates in integer thousandths of a euro and cents. The matching code reads the serialized inputs using `Decimal`. `evaluate` verifies the names and hashes of all 1,080 ZIP members before reporting results. Tests also use exact fractions to recompute 720 lines and mutate inputs and labels separately.

### Optional XML structure check

With lxml installed, point the separate checker at a local UBL 2.1 schema tree with its imports intact.

```sh
python tools/check_xsd.py generated /path/to/ubl-2.1/maindoc/UBL-Invoice-2.1.xsd
```

All 360 invoices passed this structural check using lxml 6.0.2 and the UBL 2.1 schema files bundled with factur-x 7.10 under `facturx/xsd_and_schematron/ubl-2.1`. The main XSD SHA-256 was `936eedc8e9abdff73d2c08e69e04e760fd053b3332f739b8700eb48d14ac92fc`.

## Limits and reuse

DASTA designed the cases, rules and reference implementation together. This is a regression test with public answers and repeated baskets. The frequencies and perfect reference agreement say nothing about error rates on real invoices. There is no hidden test set. Only net values, integral quantities and single discrepancies are exercised. No tax calculation, business profile, legal compliance, authenticity or payment approval is assessed. Never book these synthetic records. “2027” names the edition.

Code © 2026 DASTA GmbH, [Apache-2.0](https://github.com/DASTA-GmbH/e-invoice-benchmark-2027/blob/main/LICENSE). Original synthetic inputs, labels and results © 2026 DASTA GmbH, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Please credit DASTA GmbH, [E-Invoice Benchmark 2027, v0.1.0](https://huggingface.co/datasets/Dasta-GmbH/e-invoice-benchmark-2027), CC BY 4.0. Identify any changes.

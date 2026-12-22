"""Write the fixed 2027 edition. The design specifies labels before scoring."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile, ZipInfo

# The writer uses integer mills (thousandths of a euro) and cents.
# The separate reader uses Decimal amounts in EUR.
SCENARIOS = {
    "full": None,
    "partial_ok": None,
    "return_ok": None,
    "prior_ok": None,
    "partial_excess": "quantity",
    "return_excess": "quantity",
    "prior_excess": "quantity",
    "unit_changed": "unit",
    "price_changed": "price",
    "discount_missing": "allowance",
    "half_cent_down": "line_net",
    "already_posted": "duplicate",
}


def _money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def _net(quantity, mills, discount):
    return (quantity * mills + 5) // 10 - discount


def _invoice(order, invoice_id, lines, basket):
    prefix = "urn:oasis:names:specification:ubl:schema:xsd:"
    invoice = ET.Element(
        "Invoice",
        {
            "xmlns": prefix + "Invoice-2",
            "xmlns:cac": prefix + "CommonAggregateComponents-2",
            "xmlns:cbc": prefix + "CommonBasicComponents-2",
        },
    )

    def basic(node, name, value, **attributes):
        ET.SubElement(node, "cbc:" + name, attributes).text = str(value)

    def group(node, name):
        return ET.SubElement(node, "cac:" + name)

    def amount(node, name, cents):
        basic(node, name, _money(cents), currencyID="EUR")

    basic(invoice, "UBLVersionID", "2.1")
    basic(invoice, "ID", invoice_id)
    basic(
        invoice,
        "IssueDate",
        f"2026-{1 + (basket - 1) // 28:02d}-{1 + (basket - 1) % 28:02d}",
    )
    basic(invoice, "InvoiceTypeCode", "380")
    basic(invoice, "Note", "Synthetic exercise / Synthetische Übung")
    basic(invoice, "DocumentCurrencyCode", "EUR")
    basic(group(invoice, "OrderReference"), "ID", order["order_id"])
    for role, code in (("Supplier", order["supplier_id"]), ("Customer", "TEST-BUYER")):
        party = group(group(invoice, f"Accounting{role}Party"), "Party")
        basic(group(party, "PartyIdentification"), "ID", code)
        basic(group(party, "PartyName"), "Name", f"Synthetic {code}")

    # This artificial exercise uses net amounts only, with no tax component.
    total = sum(row["net"] for row in lines)
    totals = group(invoice, "LegalMonetaryTotal")
    for field in (
        "LineExtensionAmount",
        "TaxExclusiveAmount",
        "TaxInclusiveAmount",
        "PayableAmount",
    ):
        amount(totals, field, total)

    for number, row in enumerate(lines, start=1):
        line = group(invoice, "InvoiceLine")
        basic(line, "ID", number)
        basic(line, "InvoicedQuantity", row["billed"], unitCode=row["unit"])
        amount(line, "LineExtensionAmount", row["net"])
        basic(group(line, "OrderLineReference"), "LineID", row["line_id"])
        if row["discount"]:
            allowance = group(line, "AllowanceCharge")
            basic(allowance, "ChargeIndicator", "false")
            basic(allowance, "AllowanceChargeReason", "Fixed line discount")
            amount(allowance, "Amount", row["discount"])
        item = group(line, "Item")
        basic(item, "Name", row["name"])
        basic(group(item, "SellersItemIdentification"), "ID", row["sku"])
        price = group(line, "Price")
        # Show either the per-unit price or its equivalent per ten units.
        mills = row["mills"] * row["base"]
        basic(
            price,
            "PriceAmount",
            f"{mills // 1000}.{mills % 1000:03d}",
            currencyID="EUR",
        )
        basic(price, "BaseQuantity", row["base"], unitCode=row["unit"])

    ET.indent(invoice)
    return ET.tostring(invoice, encoding="utf-8", xml_declaration=True) + b"\n"


def _documents(basket, scenario, case_id):
    invoice_id = f"INV-{case_id}"
    supplier = f"TEST-SELLER-{(basket - 1) % 5 + 1}"
    order_id = f"PO-{case_id}"
    order = {
        "order_id": order_id,
        "supplier_id": supplier,
        "currency": "EUR",
        "lines": [],
    }
    history = {
        "order_id": order_id,
        "movements": [],
        "previously_billed": {},
        "posted_keys": [
            {"supplier_id": supplier, "invoice_id": invoice_id + "-OLD"},
            {
                "supplier_id": supplier
                if scenario == "already_posted"
                else "TEST-OTHER",
                "invoice_id": invoice_id,
            },
        ],
    }
    target = "10" if basket % 2 else "20"
    order_total = 0
    invoice_lines = []
    products = [
        ("C62", "Sealing ring / Dichtring"),
        ("MTR", "Cable / Kabel"),
        ("KGM", "Granulate / Granulat"),
    ]
    for pos, line_id in enumerate(("10", "20")):
        product = (basket + pos) % len(products)
        unit, name = products[product]
        sku = f"TEST-ITEM-{product + 1}-{basket:02d}"
        ordered = 9 + 2 * basket + 6 * pos
        mills = 1005 + 70 * basket + 330 * pos
        discount = 10 + basket + 7 * pos
        order_total += _net(ordered, mills, discount)
        order["lines"].append(
            {
                "line_id": line_id,
                "sku": sku,
                "unit": unit,
                "ordered": ordered,
                "unit_price": f"{mills // 1000}.{mills % 1000:03d}",
                "fixed_discount": _money(discount),
            }
        )

        change = scenario if line_id == target else "full"
        difference = 1 + (basket - 1) % 8
        received = ordered - difference if change.startswith("partial_") else ordered
        returned = difference if change.startswith("return_") else 0
        prior = difference if change.startswith("prior_") else 0
        history["previously_billed"][line_id] = prior
        for qty in (received // 2, received - received // 2, -returned):
            if qty:
                history["movements"].append(
                    {"line_id": line_id, "unit": unit, "quantity": qty}
                )

        billed = ordered - difference if change.endswith("_ok") else ordered
        if change == "unit_changed":
            unit = products[(product + 1) % len(products)][0]
        if change == "price_changed":
            mills += 10 * difference
        if change == "discount_missing":
            discount = 0
        net = _net(billed, mills, discount) - int(change == "half_cent_down")
        invoice_lines.append(
            {
                "line_id": line_id,
                "name": name,
                "sku": sku,
                "unit": unit,
                "billed": billed,
                "discount": discount,
                "net": net,
                "mills": mills,
                "base": 10 if (basket // 2 + pos) % 2 else 1,
            }
        )

    order["net_total"] = _money(order_total)
    if basket % 4 in (0, 1):
        invoice_lines.reverse()
    return {
        "invoice.xml": _invoice(order, invoice_id, invoice_lines, basket),
        "order.json": _as_json(order),
        "history.json": _as_json(history),
    }


def _as_json(document):
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


def generate(directory: str | Path) -> Path:
    """Create the input archive and answer key in a new directory."""
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=False)
    # Interleave the groups, keeping all labels out of the invoice filenames.
    design = [(b, s) for b in range(1, 31) for s in SCENARIOS]
    design.sort(
        key=lambda pair: hashlib.sha256(f"{pair[0]}/{pair[1]}".encode()).digest()
    )
    with (
        ZipFile(destination / "fixtures.zip", "x", ZIP_STORED) as archive,
        (destination / "cases.jsonl").open(
            "x", encoding="utf-8", newline="\n"
        ) as manifest,
    ):
        for index, (basket, scenario) in enumerate(design, 1):
            case_id = f"E27-{index:03d}"
            code = SCENARIOS[scenario]
            target = "10" if basket % 2 else "20"
            finding = code if code in (None, "duplicate") else f"{code}:{target}"
            case = {
                "case_id": case_id,
                "basket": basket,
                "scenario": scenario,
                "expected": [finding] if finding else [],
            }
            for name, content in _documents(basket, scenario, case_id).items():
                path = f"{case_id}/{name}"
                entry = ZipInfo(path, date_time=(2026, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, content)
                field = name.split(".")[0]
                case[field] = path
                case[field + "_sha256"] = hashlib.sha256(content).hexdigest()
            manifest.write(json.dumps(case, sort_keys=True) + "\n")
    return destination

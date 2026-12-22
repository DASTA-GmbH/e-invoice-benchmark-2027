"""Read the documented synthetic subset. No generator or answer key is used."""

import re
from decimal import ROUND_HALF_UP, Decimal, localcontext
from xml.etree import ElementTree as ET

NS = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "a": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "b": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _one(parent, path):
    nodes = parent.findall(path, NS)
    _require(len(nodes) == 1, f"Expected exactly one {path}")
    return nodes[0]


def _text(parent, path):
    text = _one(parent, path).text
    _require(text and text.strip(), f"Missing value for {path}")
    return text.strip()


def _decimal(value):
    _require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,3})?", value),
        "Expected a non-negative decimal string with at most three decimal places",
    )
    return Decimal(value)


def _amount(parent, path):
    _require(_one(parent, path).get("currencyID") == "EUR", "Expected EUR amount")
    return _decimal(_text(parent, path))


def _integer(value):
    _require(
        type(value) is int and abs(value) <= 1_000_000,
        "Expected small integer quantity",
    )
    return value


def _quantity(parent, path):
    value = _text(parent, path)
    _require(
        re.fullmatch("[1-9][0-9]{0,5}", value), "Expected positive integer quantity"
    )
    unit = _one(parent, path).get("unitCode")
    _require(unit, "Missing unit code")
    return int(value), unit


def _root(xml):
    _require(isinstance(xml, bytes) and len(xml) <= 100_000, "Expected small XML bytes")
    plain = xml.decode("utf-8")
    _require("<!DOCTYPE" not in plain and "\x00" not in plain, "Unsupported XML")
    root = ET.fromstring(plain)
    _require(root.tag == "{" + NS["inv"] + "}Invoice", "Expected UBL Invoice")
    _require(_text(root, "b:DocumentCurrencyCode") == "EUR", "Expected EUR invoice")
    return root


def totals_differ(invoice: bytes, order: dict) -> bool:
    """Baseline alert, based solely on header net and full order net."""
    total = _amount(_root(invoice), "a:LegalMonetaryTotal/b:TaxExclusiveAmount")
    _require(order["currency"] == "EUR", "Expected EUR order")
    return total != _decimal(order["net_total"])


def _quantities(lines, history):
    received = dict.fromkeys(lines, 0)
    for event in history["movements"]:
        ref = event["line_id"]
        _require(
            ref in lines and event["unit"] == lines[ref]["unit"], "Unmatched movement"
        )
        received[ref] += _integer(event["quantity"])
    prior = history["previously_billed"]
    _require(set(prior) == set(lines), "Incomplete billing history")
    remaining = {}
    for ref, row in lines.items():
        booked = _integer(prior[ref])
        ordered = _integer(row["ordered"])
        _require(0 <= booked <= received[ref] <= ordered, "Unsupported receipt history")
        remaining[ref] = received[ref] - booked
    return remaining


def _line_checks(line, ref, row, available):
    sku = _text(line, "a:Item/a:SellersItemIdentification/b:ID")
    _require(sku == row["sku"], "Item does not match order reference")
    qty, unit = _quantity(line, "b:InvoicedQuantity")
    base, price_unit = _quantity(line, "a:Price/b:BaseQuantity")
    _require(unit == price_unit, "Inconsistent price unit")
    price = _amount(line, "a:Price/b:PriceAmount")
    allowances = line.findall("a:AllowanceCharge", NS)
    discount = Decimal(0)
    if allowances:
        _require(
            len(allowances) == 1
            and _text(allowances[0], "b:ChargeIndicator") == "false",
            "Only one fixed line allowance is supported",
        )
        discount = _amount(allowances[0], "b:Amount")
    net = _amount(line, "b:LineExtensionAmount")

    if unit != row["unit"]:
        yield f"unit:{ref}"
    else:
        if qty > available:
            yield f"quantity:{ref}"
        if price != _decimal(row["unit_price"]) * base:
            yield f"price:{ref}"
    if discount != _decimal(row["fixed_discount"]):
        yield f"allowance:{ref}"
    # Use invoice values here to avoid re-labelling an agreed-price discrepancy.
    calculated = (price * qty / base - discount).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    if net != calculated:
        yield f"line_net:{ref}"


def _compare(invoice, order, history):
    root = _root(invoice)
    order_id = _text(root, "a:OrderReference/b:ID")
    supplier = _text(
        root, "a:AccountingSupplierParty/a:Party/a:PartyIdentification/b:ID"
    )
    _require(
        order_id == order["order_id"] == history["order_id"], "Order reference mismatch"
    )
    _require(
        order["currency"] == "EUR" and supplier == order["supplier_id"],
        "Order mismatch",
    )
    invoice_id = _text(root, "b:ID")
    findings = []
    if any(
        key["supplier_id"] == supplier and key["invoice_id"] == invoice_id
        for key in history["posted_keys"]
    ):
        findings.append("duplicate")

    lines = {row["line_id"]: row for row in order["lines"]}
    _require(
        lines and len(lines) == len(order["lines"]), "Missing or repeated order lines"
    )
    available = _quantities(lines, history)
    seen = set()
    for line in root.findall("a:InvoiceLine", NS):
        ref = _text(line, "a:OrderLineReference/b:LineID")
        _require(ref in lines and ref not in seen, "Unknown or repeated line reference")
        seen.add(ref)
        findings.extend(_line_checks(line, ref, lines[ref], available[ref]))
    _require(seen == set(lines), "Missing invoice line")
    return sorted(findings)


def compare(invoice: bytes, order: dict, history: dict) -> list[str]:
    """Return sorted findings for one trusted benchmark bundle, without its label.

    The inputs are UTF-8 UBL invoice bytes and the two decoded JSON objects.
    Unsupported or incomplete fixture fields can raise ValueError.
    """
    try:
        with localcontext() as context:
            context.prec = 32
            return _compare(invoice, order, history)
    except (ET.ParseError, KeyError, TypeError, ArithmeticError) as error:
        raise ValueError(f"Invalid benchmark input: {error}") from error

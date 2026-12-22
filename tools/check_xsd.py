"""Optional local structural check, separate from the benchmark and scoring."""

import argparse
from pathlib import Path
from zipfile import ZipFile

from lxml import etree


def main():
    parser = argparse.ArgumentParser(
        description="Check all invoice XMLs against a local UBL XSD"
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "schema", type=Path, help="Local maindoc/UBL-Invoice-2.1.xsd with imports"
    )
    args = parser.parse_args()
    xml_parser = etree.XMLParser(resolve_entities=False, no_network=True)
    schema = etree.XMLSchema(etree.parse(str(args.schema), xml_parser))
    with ZipFile(args.directory / "fixtures.zip") as archive:
        names = [name for name in archive.namelist() if name.endswith(".xml")]
        if len(names) != 360 or set(names) != {
            f"E27-{n:03d}/invoice.xml" for n in range(1, 361)
        }:
            parser.error("Expected the complete set of 360 invoice XMLs")
        failed = 0
        for name in names:
            try:
                schema.assertValid(etree.fromstring(archive.read(name), xml_parser))
            except (etree.DocumentInvalid, etree.XMLSyntaxError) as error:
                failed += 1
                print(f"{name}: {error}")
        print(
            f"UBL Invoice XSD: {len(names) - failed}/{len(names)} passed, {failed} failed"
        )
        if failed:
            raise SystemExit(1)


if __name__ == "__main__":
    main()

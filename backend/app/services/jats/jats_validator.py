
"""Provjerava JATS XML prema DTD-u i dodatnim pravilima."""

import argparse
import sys
from pathlib import Path
from typing import Any

from lxml import etree


VALIDATOR_VERSION = "0.1.0"


def parse_xml(xml_path: Path) -> etree._ElementTree:
    """Ucitava XML bez automatskog preuzimanja vanjskih resursa."""
    parser = etree.XMLParser(
        resolve_entities=False,
        load_dtd=False,
        no_network=True,
        remove_blank_text=False,
        huge_tree=False,
    )

    return etree.parse(str(xml_path), parser)


def validate_dtd(
    document: etree._ElementTree,
    dtd_path: Path,
) -> tuple[bool, list[str]]:
    """Provjerava dokument prema lokalnom JATS DTD-u."""
    dtd = etree.DTD(str(dtd_path))
    is_valid = dtd.validate(document)

    errors = [
        str(error)
        for error in dtd.error_log
    ]

    return is_valid, errors


def validate_unique_ids(
    document: etree._ElementTree,
) -> list[str]:
    """Pronala zi ponovljene vrijednosti id atributa."""
    ids = document.xpath("//@id")
    seen: set[str] = set()
    duplicates: set[str] = set()

    for item in ids:
        value = str(item)

        if value in seen:
            duplicates.add(value)
        else:
            seen.add(value)

    return [
        f"Duplicate ID: {value}"
        for value in sorted(duplicates)
    ]


def validate_xrefs(
    document: etree._ElementTree,
) -> list[str]:
    """Provjerava postoje li ciljevi internih xref poveznica."""
    existing_ids = {
        str(value)
        for value in document.xpath("//@id")
    }

    errors: list[str] = []

    for element in document.xpath("//*[@rid]"):
        rid_value = element.get("rid", "")
        target_ids = rid_value.split()

        for target_id in target_ids:
            if target_id not in existing_ids:
                element_name = etree.QName(element).localname
                errors.append(
                    f"Missing xref target '{target_id}' "
                    f"on element <{element_name}>"
                )

    return errors


def validate_article_structure(
    document: etree._ElementTree,
) -> list[str]:
    """Provjerava osnovnu strukturu JATS dokumenta."""
    errors: list[str] = []
    root = document.getroot()

    if etree.QName(root).localname != "article":
        errors.append("Root element must be <article>.")

    if root.get("dtd-version") != "1.1":
        errors.append("Expected dtd-version='1.1'.")

    if document.find("front") is None:
        errors.append("Missing <front> element.")

    if document.find("body") is None:
        errors.append("Missing <body> element.")

    if document.find("back") is None:
        errors.append("Missing <back> element.")

    return errors


def validate_document(
    xml_path: Path,
    dtd_path: Path,
) -> dict[str, Any]:
    """Izvrsava sve provjere i vraca objedinjeni rezultat."""
    result: dict[str, Any] = {
        "validator_version": VALIDATOR_VERSION,
        "xml_file": str(xml_path),
        "dtd_file": str(dtd_path),
        "xml_syntax_valid": False,
        "dtd_valid": False,
        "structure_valid": False,
        "errors": [],
    }

    if not xml_path.is_file():
        result["errors"].append(
            f"XML file not found: {xml_path}"
        )
        return result

    if not dtd_path.is_file():
        result["errors"].append(
            f"DTD file not found: {dtd_path}"
        )
        return result

    try:
        document = parse_xml(xml_path)
        result["xml_syntax_valid"] = True
    except (etree.XMLSyntaxError, OSError) as error:
        result["errors"].append(
            f"XML syntax error: {error}"
        )
        return result

    try:
        dtd_valid, dtd_errors = validate_dtd(
            document,
            dtd_path,
        )
        result["dtd_valid"] = dtd_valid
        result["errors"].extend(dtd_errors)
    except (etree.DTDParseError, OSError) as error:
        result["errors"].append(
            f"DTD loading error: {error}"
        )

    structure_errors = validate_article_structure(document)
    duplicate_errors = validate_unique_ids(document)
    xref_errors = validate_xrefs(document)

    result["errors"].extend(structure_errors)
    result["errors"].extend(duplicate_errors)
    result["errors"].extend(xref_errors)

    result["structure_valid"] = not (
        structure_errors
        or duplicate_errors
        or xref_errors
    )

    return result


def print_report(result: dict[str, Any]) -> None:
    """Ispisuje rezultate provjere u terminal."""
    print("JATS XML validation")
    print("===================")
    print(f"Validator version: {result['validator_version']}")
    print(f"XML file: {result['xml_file']}")
    print(f"DTD file: {result['dtd_file']}")
    print()

    checks = [
        ("XML syntax", result["xml_syntax_valid"]),
        ("JATS 1.1 DTD", result["dtd_valid"]),
        ("Article structure and IDs", result["structure_valid"]),
    ]

    for label, passed in checks:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {label}")

    errors = result["errors"]

    print()
    print(f"Total errors: {len(errors)}")

    if errors:
        print()
        for index, error in enumerate(errors, start=1):
            print(f"{index}. {error}")

    if all(passed for _, passed in checks):
        print()
        print("Validation completed successfully.")
    else:
        print()
        print("Validation failed.")


def main() -> int:
    """Obradjuje argumente i pokrece provjeru XML dokumenta."""
    parser = argparse.ArgumentParser(
        description="Validate JATS XML against JATS 1.1 DTD."
    )

    parser.add_argument(
        "xml",
        type=Path,
        help="Path to the XML document.",
    )

    parser.add_argument(
        "--dtd",
        type=Path,
        required=True,
        help="Path to JATS-journalpublishing1.dtd.",
    )

    args = parser.parse_args()

    result = validate_document(
        args.xml,
        args.dtd,
    )

    print_report(result)

    return 0 if (
        result["xml_syntax_valid"]
        and result["dtd_valid"]
        and result["structure_valid"]
    ) else 1


if __name__ == "__main__":
    sys.exit(main())


"""
Semantic classification of blocks extracted from Pandoc JSON.

Ovaj modul prepoznaje moguće uloge blokova na temelju teksta,
formatiranja, položaja i konteksta dokumenta.
Izvorni Pandoc sadržaj ostaje sačuvan.
"""

import argparse
import json
import re
from pathlib import Path


def normalize_text(value):
    """Normalizira tekst za usporedbu."""
    return re.sub(r"\s+", " ", value or "").strip()


def is_top_level(record):
    """Provjerava nalazi li se blok na glavnoj razini dokumenta."""
    return bool(record.get("is_top_level"))


def classify_top_level_blocks(records):
    """Klasificira blokove na glavnoj razini dokumenta."""
    top_records = [
        record
        for record in records
        if is_top_level(record)
    ]

    text_records = [
        record
        for record in top_records
        if normalize_text(record.get("text"))
    ]

    keyword_pattern = re.compile(
        r"^(key\s*words?|keywords|ključne\s*riječi)"
        r"\s*[:.]?\s*",
        re.IGNORECASE,
    )

    date_pattern = re.compile(
        r"^(received|accepted|published|submitted)\s*:",
        re.IGNORECASE,
    )

    heading_pattern = re.compile(
        r"^\s*\d+(?:\.\d+)*\.?\s+\S"
    )

    # Pronalazi prvi mogući naslov nakon početnih metapodatkovnih tablica.
    title_candidate = None

    for record in text_records:
        if record["pandoc_type"] == "Table":
            continue

        if record["pandoc_type"] not in {
            "Para",
            "Plain",
            "Header",
        }:
            continue

        text = normalize_text(record.get("text"))

        if len(text) >= 12 and not heading_pattern.match(text):
            title_candidate = record
            break

    if title_candidate:
        title_candidate["classification"] = (
            "section_heading_candidate"
        )
        title_candidate["confidence"] = "medium"
        title_candidate["candidate_role"] = "article_title"

    abstract_mode = False
    references_mode = False

    for record in top_records:
        text = normalize_text(record.get("text"))

        if not text:
            continue

        # Naslov članka već je prepoznat i ne smije se ponovno klasificirati.
        if record is title_candidate:
            continue

        normalized = text.rstrip(":").casefold()

        # Prepoznaje naslove sažetaka.
        if normalized in {"abstract", "sažetak"}:
            record["classification"] = "abstract_heading"
            record["confidence"] = "high"
            abstract_mode = True
            references_mode = False
            continue

        # Prepoznaje početak popisa literature.
        if normalized in {
            "references",
            "bibliography",
            "literatura",
            "reference",
        }:
            record["classification"] = "references_heading"
            record["confidence"] = "high"
            abstract_mode = False
            references_mode = True
            continue

        # Prepoznaje ključne riječi.
        if keyword_pattern.match(text):
            record["classification"] = "keywords"
            record["confidence"] = "high"
            abstract_mode = False
            continue

        # Prepoznaje uredničke datume.
        if date_pattern.match(text):
            record["classification"] = "editorial_date"
            record["confidence"] = "medium"
            continue

        # Prepoznaje reference nakon naslova literature.
        if references_mode:
            record["classification"] = "reference_candidate"
            record["confidence"] = "medium"
            continue

        # Prepoznaje tekst sažetka.
        if abstract_mode:
            record["classification"] = "abstract_text"
            record["confidence"] = "medium"
            continue

        if record["pandoc_type"] == "Table":
            record["classification"] = "table"
            record["confidence"] = "high"
            continue

        if record["pandoc_type"] in {
            "BulletList",
            "OrderedList",
        }:
            record["classification"] = "list"
            record["confidence"] = "high"
            continue

        if record["pandoc_type"] == "Header":
            record["classification"] = (
                "section_heading_candidate"
            )
            record["confidence"] = "high"
            record["candidate_role"] = "section_heading"
            continue

        if record["pandoc_type"] == "Figure":
            record["classification"] = "figure"
            record["confidence"] = "high"
            continue

        # Prepoznaje naslove oblikovane kao podebljani odlomci.
        if (
            record["pandoc_type"] == "Para"
            and "Strong" in record.get("formatting", [])
        ):
            if heading_pattern.match(text) or (
                text.upper() == text
                and len(text) < 120
                and len(text.split()) <= 12
            ):
                record["classification"] = (
                    "section_heading_candidate"
                )
                record["confidence"] = "medium"
                record["candidate_role"] = "section_heading"

    # Autori i afilijacije prepoznaju se u području neposredno iza naslova.
    if title_candidate:
        title_index = top_records.index(title_candidate)

        for record in top_records[
            title_index + 1:title_index + 13
        ]:
            if record["classification"] != "unclassified":
                continue

            text = normalize_text(record.get("text"))

            if not text:
                continue

            if re.search(
                r"\b(university|faculty|institute|department|college|"
                r"sveučilište|fakultet|institut|odjel)\b",
                text,
                re.IGNORECASE,
            ):
                record["classification"] = "affiliation_candidate"
                record["confidence"] = "medium"

            elif (
                len(text.split()) <= 7
                and not re.search(r"[.!?;]", text)
                and record["pandoc_type"] in {"Para", "Plain"}
            ):
                record["classification"] = "author_candidate"
                record["confidence"] = "low"


def classify_document(parsed):
    """Dodjeljuje klasifikacije i ažurira statistiku."""
    records = parsed.get("blocks", [])

    # Klasifikacija se provodi samo nad blokovima glavne razine.
    classify_top_level_blocks(records)

    counts = {}

    for record in records:
        classification = record.get(
            "classification",
            "unclassified"
        )

        counts[classification] = (
            counts.get(classification, 0) + 1
        )

    result = {
        **parsed,
        "classifier_version": "0.1.0",
        "summary": {
            **parsed.get("summary", {}),
            "classifications": counts,
        },
        "blocks": records,
    }

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Classify blocks extracted from Pandoc JSON."
    )

    parser.add_argument(
        "input",
        help="Path to the *_parsed.json file."
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Path to the classified JSON file."
    )

    args = parser.parse_args()

    input_path = Path(args.input)

    output_path = (
        Path(args.output)
        if args.output
        else input_path.with_name(
            input_path.stem.replace("_parsed", "")
            + "_classified.json"
        )
    )

    try:
        with input_path.open("r", encoding="utf-8") as file:
            parsed = json.load(file)

        if (
            not isinstance(parsed, dict)
            or not isinstance(parsed.get("blocks"), list)
        ):
            raise ValueError(
                "Input is not a valid parsed document."
            )

        result = classify_document(parsed)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with output_path.open("w", encoding="utf-8") as file:
            json.dump(
                result,
                file,
                ensure_ascii=False,
                indent=2
            )

    except (OSError, json.JSONDecodeError, ValueError) as error:
        raise SystemExit(
            f"Classification failed: {error}"
        ) from error

    print("Classification completed successfully.")
    print(f"Output saved to: {output_path}")
    print("Classification summary:")

    for name, count in sorted(
        result["summary"]["classifications"].items()
    ):
        print(f"  {name}: {count}")


if __name__ == "__main__":
    main()


"""
Automatic classification of parsed article blocks.
Dodjeljuje prijedloge kategorija bez izmjene izvornog teksta.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path


def normalize(text):
    # priprema tekst za usporedbu
    return re.sub(r"\s+", " ", text or "").strip()


def create_block_id(path):
    # stvara stabilan identifikator bloka
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]


def classify_blocks(parsed):
    # klasificira blokove glavne razine dokumenta
    blocks = parsed.get("blocks", [])
    top_level = [b for b in blocks if b.get("is_top_level")]

    for block in blocks:
        block["id"] = create_block_id(block["path"])
        block["classification"] = "other"
        block["confidence"] = "low"

    meaningful = [
        b for b in top_level
        if normalize(b.get("text"))
        and b.get("pandoc_type") in {"Para", "Plain", "Header"}
    ]

    title = meaningful[0] if meaningful else None

    if title:
        title["classification"] = "article_title"
        title["confidence"] = "medium"

    # pronalazi granice sazetka i literature
    abstract_mode = False
    references_mode = False
    translation_table_index = None

    for index, block in enumerate(top_level):
        text = normalize(block.get("text"))
        lowered = text.casefold().rstrip(":")
        block_type = block.get("pandoc_type")

        if block is title:
            continue

        if block_type == "Table":
            if references_mode:
                translation_table_index = index
                references_mode = False
                continue

            block["classification"] = "metadata_table"
            block["confidence"] = "high"
            continue

        if lowered in {"abstract", "sažetak"}:
            block["classification"] = "abstract_heading"
            block["confidence"] = "high"
            abstract_mode = True
            references_mode = False
            continue

        if lowered in {
            "references",
            "reference",
            "bibliography",
            "literatura",
        }:
            block["classification"] = "references_heading"
            block["confidence"] = "high"
            references_mode = True
            abstract_mode = False
            continue

        if re.match(
            r"^(key\s*words?|keywords|ključne\s*riječi)\s*:",
            text,
            re.I,
        ):
            block["classification"] = "keywords"
            block["confidence"] = "high"
            abstract_mode = False
            continue

        if re.match(
            r"^(received|accepted|submitted|published)\s*:",
            text,
            re.I,
        ):
            block["classification"] = "editorial_date"
            block["confidence"] = "medium"
            continue

        if references_mode:
            block["classification"] = "reference"
            block["confidence"] = "medium"
            continue

        if abstract_mode:
            block["classification"] = "abstract_text"
            block["confidence"] = "medium"
            continue

        if block_type in {"BulletList", "OrderedList"}:
            block["classification"] = "list"
            block["confidence"] = "high"
            continue

        if block_type == "Figure":
            block["classification"] = "figure"
            block["confidence"] = "high"
            continue

        if block_type == "Table":
            block["classification"] = "table"
            block["confidence"] = "high"
            continue

        if block_type == "Header":
            block["classification"] = "section_heading"
            block["confidence"] = "high"
            continue

        # prepoznaje numerirane i podebljane naslove
        heading = re.match(r"^\d+(?:\.\d+)*\.?\s+\S", text)
        bold_heading = (
            "Strong" in block.get("formatting", [])
            and text.upper() == text
            and len(text) < 120
            and len(text.split()) <= 12
        )

        if heading or bold_heading:
            block["classification"] = "section_heading"
            block["confidence"] = "medium"

    # prepoznaje autore i afilijacije prije sazetka
    front_end = next(
        (
            i for i, block in enumerate(top_level)
            if block.get("classification") == "abstract_heading"
        ),
        len(top_level),
    )

    title_position = top_level.index(title) if title in top_level else -1
    candidates = top_level[title_position + 1:front_end]

    for block in candidates:
        if block["classification"] != "other":
            continue

        text = normalize(block.get("text"))

        if re.search(
            r"\b(university|faculty|institute|department|college|"
            r"sveučilište|fakultet|institut|odjel)\b",
            text,
            re.I,
        ):
            block["classification"] = "affiliation"
            block["confidence"] = "medium"

        elif (
            len(text.split()) <= 7
            and not re.search(r"[.!?;]", text)
            and block.get("pandoc_type") in {"Para", "Plain"}
        ):
            block["classification"] = "author"
            block["confidence"] = "low"

    # prepoznaje prijevod nakon druge metapodatkovne tablice
    if translation_table_index is not None:
        translated = top_level[translation_table_index + 1:]

        if translated:
            translated[0]["classification"] = "translated_article_title"
            translated[0]["confidence"] = "medium"

        translated_abstract = False

        for block in translated[1:]:
            text = normalize(block.get("text"))
            lowered = text.casefold().rstrip(":")

            if lowered in {"abstract", "sažetak"}:
                block["classification"] = "translated_abstract_heading"
                translated_abstract = True
                continue

            if re.match(
                r"^(ključne riječi|kljucne rijeci|keywords?)\s*:",
                text,
                re.I,
            ):
                block["classification"] = "translated_keywords"
                translated_abstract = False
                continue

            if translated_abstract:
                block["classification"] = "translated_abstract"
                continue

            if block["classification"] == "reference":
                if re.search(
                    r"\b(fakultet|sveučilište|university|faculty|"
                    r"e-mail|email|opatija|croatia|hrvatska)\b",
                    text,
                    re.I,
                ):
                    block["classification"] = "translated_affiliation"
                else:
                    block["classification"] = "translated_author"

    # priprema sazetak klasifikacija
    counts = {}

    for block in blocks:
        category = block["classification"]
        counts[category] = counts.get(category, 0) + 1

    result = {
        **parsed,
        "classifier_version": "0.3.0",
        "summary": {
            **parsed.get("summary", {}),
            "classifications": counts,
        },
    }

    return result


def main():
    # ucitava parsirane blokove i sprema klasifikacije
    parser = argparse.ArgumentParser(
        description="Classify parsed article blocks."
    )
    parser.add_argument("input", help="Path to parsed JSON.")
    parser.add_argument("-o", "--output", help="Output JSON path.")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else (
        input_path.with_name(
            input_path.stem.replace("_parsed", "") + "_classified.json"
        )
    )

    with input_path.open("r", encoding="utf-8") as file:
        parsed = json.load(file)

    result = classify_blocks(parsed)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)

    print("Classification completed successfully.")
    print(f"Output saved to: {output_path}")

    for category, count in sorted(
        result["summary"]["classifications"].items()
    ):
        print(f"  {category}: {count}")


if __name__ == "__main__":
    main()

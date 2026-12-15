
"""
Izgradnja hijerarhijske strukture članka iz izlaza Pandoc parsera.

Modul ne generira JATS XML. Čuva izvorne Pandoc blokove i grupira ih
u privremeni model članka koji će kasnije koristiti uredničko sučelje.
"""

import argparse
import json
import re
from pathlib import Path


def normalize_text(value):
    """Normalizira tekst za usporedbu, bez izmjene izvornog sadržaja."""
    return re.sub(r"\s+", " ", value or "").strip()


def is_top_level(block):
    """Vraća samo blokove izravno na razini dokumenta."""
    return bool(re.fullmatch(r"blocks\[\d+\]", block.get("path", "")))


def language_from_label(text):
    """Određuje jezik prema poznatim oznakama sažetka i ključnih riječi."""
    value = normalize_text(text).casefold()
    if value in {"abstract", "key words:", "keywords:"}:
        return "en"
    if value in {"sažetak", "ključne riječi:", "kljucne rijeci:"}:
        return "hr"
    return None


def classify_title(block):
    """Prepoznaje mogući naslov članka među nenumeriranim kandidatima."""
    text = normalize_text(block.get("text"))
    return (
        block.get("classification") == "section_heading_candidate"
        and not re.match(r"^\d+(\.\d+)*\.?\s", text)
    )


def classify_caption(text):
    """Prepoznaje česte oznake slika, grafikona, tablica i izvora."""
    value = normalize_text(text)
    if re.match(r"^(figure|fig\.?|slika)\s*\d+", value, re.IGNORECASE):
        return "figure_caption"
    if re.match(r"^(graph|grafikon)\s*\d+", value, re.IGNORECASE):
        return "figure_caption"
    if re.match(r"^(table|tablica)\s*\d+", value, re.IGNORECASE):
        return "table_caption"
    if re.match(r"^(source|izvor)\s*:", value, re.IGNORECASE):
        return "source_note"
    return None


def make_metadata_item(block, language=None):
    """Stvara metapodatkovni element uz očuvanje izvornog Pandoc bloka."""
    item = {
        "text": block.get("text", ""),
        "source": block.get("source"),
        "review_required": True,
    }
    if language:
        item["language"] = language
    return item


def extract_metadata(blocks):
    """Izdvaja osnovne bibliografske podatke iz prve metapodatkovne tablice."""
    first_table = next((b for b in blocks if b.get("pandoc_type") == "Table"), None)
    if not first_table:
        return {"fields": {}, "source": None}

    text = normalize_text(first_table.get("text", ""))
    fields = {}
    patterns = {
        "doi": r"(https?://doi\.org/.*?)(?=Creative Commons|Original scientific|$)",
        "received_date": r"Received:\s*([^.]*(?:\.\s*\d+\.)?\s*\d{4}\.)",
        "accepted_date": r"Accepted:\s*([^.]*(?:\.\s*\d+\.)?\s*\d{4}\.)",
    }

    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            fields[key] = match.group(1).strip()

    article_type = re.search(
        r"(Original\s+scientific\s+paper)", text, re.IGNORECASE
    )
    if article_type:
        fields["article_type"] = article_type.group(1)

    license_match = re.search(
        r"(Creative Commons Attribution\s*[–-]\s*NonCommercial\s*4\.0\s+International License)",
        text,
        re.IGNORECASE,
    )
    if license_match:
        fields["license"] = license_match.group(1)

    return {"fields": fields, "source": first_table.get("source")}


def looks_like_affiliation(text):
    """Prepoznaje afilijaciju po tipičnim akademskim i kontaktnim oznakama."""
    value = normalize_text(text).casefold()
    indicators = (
        "e-mail:", "email:", "university", "faculty", "sveučilište",
        "fakultet", "university of", "institut", "department",
        "postdoctoral", "professor", "asistent", "poslijedoktor",
        "primorska", "opatija", "croatia", "hrvatska",
    )
    return any(marker in value for marker in indicators)


def find_translation_start(blocks, references_start):
    """Nalazi tablicu ponovljenih metapodataka iza popisa literature."""
    if references_start is None:
        return None

    for index in range(references_start + 1, len(blocks)):
        if blocks[index].get("pandoc_type") == "Table":
            return index

    return None


def walk_nodes(value, path="source"):
    """Rekurzivno prolazi kroz Pandoc stablo i vraća tipizirane čvorove."""
    if isinstance(value, dict):
        node_type = value.get("t")
        if node_type:
            yield path, value

        for key, child in value.items():
            yield from walk_nodes(child, f"{path}.{key}")

    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_nodes(child, f"{path}[{index}]")


def collect_assets(blocks):
    """Prikuplja stvarne Image čvorove bez pretpostavljanja njihove namjene."""
    assets = []

    for block in blocks:
        source = block.get("source")

        for node_path, node in walk_nodes(source):
            if node.get("t") != "Image":
                continue

            content = node.get("c", [])
            if len(content) < 3:
                continue

            attr = content[0] if isinstance(content[0], list) else []
            target = content[2] if isinstance(content[2], list) else []

            attributes = {}
            if len(attr) > 2 and isinstance(attr[2], list):
                attributes = {
                    str(key): str(value)
                    for key, value in attr[2]
                    if isinstance(key, str)
                }

            assets.append({
                "alt": "".join(
                    part.get("c", "")
                    for part in content[1]
                    if isinstance(part, dict) and part.get("t") == "Str"
                ),
                "target": target[0] if target else None,
                "title": target[1] if len(target) > 1 else None,
                "attributes": attributes,
                "source_path": block.get("path"),
                "node_path": node_path,
                "review_required": True,
            })

    return assets


def build_translation(blocks, start_index):
    """Grupira hrvatski naslov, autore, afilijacije, sažetak i ključne riječi."""
    translation = {
        "language": "hr",
        "article_title": None,
        "authors": [],
        "abstract": None,
        "keywords": [],
        "metadata_candidates": [],
        "review_required": True,
    }

    content = [
        block for block in blocks[start_index:]
        if normalize_text(block.get("text"))
    ]

    if not content:
        return translation

    title_block = content[0]
    translation["article_title"] = make_metadata_item(title_block, "hr")
    pending_author = None

    for block in content[1:]:
        category = block.get("classification")
        text = normalize_text(block.get("text"))

        if category == "abstract_heading":
            if pending_author:
                translation["authors"].append(pending_author)
                pending_author = None

            translation["metadata_candidates"].append({
                "kind": "abstract_heading",
                "text": block.get("text", ""),
                "language": "hr",
                "source": block.get("source"),
            })

        elif category == "abstract_text":
            translation["abstract"] = make_metadata_item(block, "hr")

        elif category == "keywords":
            translation["keywords"].append(make_metadata_item(block, "hr"))

        elif category == "reference_candidate":
            if looks_like_affiliation(text):
                if pending_author:
                    pending_author["affiliations"].append(
                        make_metadata_item(block, "hr")
                    )
                else:
                    translation["metadata_candidates"].append({
                        "kind": "unmatched_affiliation_candidate",
                        **make_metadata_item(block, "hr"),
                    })
            else:
                if pending_author:
                    translation["authors"].append(pending_author)

                pending_author = {
                    "name": block.get("text", ""),
                    "affiliations": [],
                    "source": block.get("source"),
                    "language": "hr",
                    "review_required": True,
                }

        else:
            translation["metadata_candidates"].append({
                "kind": "unclassified_translation_metadata",
                **make_metadata_item(block, "hr"),
            })

    if pending_author:
        translation["authors"].append(pending_author)

    return translation


def build_article(parsed):
    """Gradi model članka i zadržava izvor za svaki prepoznati element."""
    blocks = [
        block for block in parsed.get("blocks", [])
        if is_top_level(block)
    ]

    article = {
        "model_version": "0.3.0",
        "source_parser_version": parsed.get("parser_version"),
        "pandoc_api_version": parsed.get("pandoc_api_version"),
        "metadata": extract_metadata(blocks),
        "front": {
            "article_title": None,
            "authors": [],
            "abstracts": [],
            "keywords": [],
            "translations": [],
            "metadata_candidates": [],
        },
        "body": [],
        "back": {
            "references": [],
            "other_content": [],
            "acknowledgements": [],
        },
        "figures": [],
        "tables": [],
        "image_assets": [],
        "unassigned": [],
    }

    # Prva tablica na početku dokumenta nosi metapodatke, a ne sadržaj članka.
    first_table_index = next(
        (
            index for index, block in enumerate(blocks)
            if block.get("pandoc_type") == "Table"
        ),
        None,
    )

    metadata_table_indices = set()
    if first_table_index is not None:
        metadata_table_indices.add(first_table_index)

    first_author_index = next(
        (
            index for index, block in enumerate(blocks)
            if block.get("classification") == "author_candidate"
        ),
        len(blocks),
    )

    title_index = next(
        (
            index
            for index, block in enumerate(blocks[:first_author_index])
            if classify_title(block)
        ),
        None,
    )

    if title_index is not None:
        title_block = blocks[title_index]
        article["front"]["article_title"] = {
            **make_metadata_item(title_block, "en"),
            "confidence": "medium",
        }

    # Autori i afilijacije u izvornom zaglavlju dolaze naizmjenično.
    pending_author = None

    for block in blocks:
        category = block.get("classification")

        if category == "author_candidate":
            if pending_author:
                article["front"]["authors"].append(pending_author)

            pending_author = {
                "name": block.get("text", ""),
                "affiliations": [],
                "source": block.get("source"),
                "language": "en",
                "review_required": True,
            }

        elif category == "affiliation_candidate" and pending_author:
            pending_author["affiliations"].append(
                make_metadata_item(block, "en")
            )

    if pending_author:
        article["front"]["authors"].append(pending_author)

    references_start = next(
        (
            index for index, block in enumerate(blocks)
            if block.get("classification") == "references_heading"
        ),
        None,
    )

    translation_start = find_translation_start(blocks, references_start)
    translation_content_start = (
        translation_start + 1
        if translation_start is not None
        else None
    )

    if translation_start is not None:
        metadata_table_indices.add(translation_start)

    # Engleski sažetak i ključne riječi izdvajaju se prije literature.
    active_language = None

    for index, block in enumerate(blocks):
        if references_start is not None and index >= references_start:
            break

        category = block.get("classification")
        text = block.get("text", "")

        if category == "abstract_heading":
            active_language = language_from_label(text)

            article["front"]["metadata_candidates"].append({
                "kind": "abstract_heading",
                "text": text,
                "language": active_language,
                "source": block.get("source"),
            })

        elif category == "abstract_text":
            article["front"]["abstracts"].append(
                make_metadata_item(block, active_language)
            )

        elif category == "keywords":
            language = (
                "hr"
                if normalize_text(text).casefold().startswith(
                    ("ključne riječi:", "kljucne rijeci:")
                )
                else "en"
            )

            article["front"]["keywords"].append(
                make_metadata_item(block, language)
            )

    # Glavni sadržaj i literatura obrađuju se redom, bez ponavljanja naslova.
    in_references = False
    current_section = None

    for index, block in enumerate(blocks):
        category = block.get("classification")
        text = block.get("text", "")
        normalized = normalize_text(text)

        if index in metadata_table_indices:
            continue

        # Preskače naslov jer je već spremljen u front.article_title.
        if index == title_index:
            continue

        if category == "references_heading":
            in_references = True
            continue

        if translation_start is not None and index >= translation_start:
            break

        if in_references:
            if category == "reference_candidate":
                article["back"]["references"].append(
                    make_metadata_item(block)
                )

            elif normalized:
                article["back"]["other_content"].append({
                    "text": text,
                    "pandoc_type": block.get("pandoc_type"),
                    "source": block.get("source"),
                })

            continue

        if category in {
            "author_candidate",
            "affiliation_candidate",
            "abstract_heading",
            "abstract_text",
            "keywords",
        }:
            continue

        if category == "section_heading_candidate":
            heading_text = normalized
            level_match = re.match(
                r"^(\d+(?:\.\d+)*)\.?\s+",
                heading_text,
            )
            level = (
                level_match.group(1).count(".") + 1
                if level_match
                else 1
            )

            current_section = {
                "title": heading_text,
                "level": level,
                "content": [],
                "source": block.get("source"),
                "review_required": True,
            }

            if heading_text.casefold() in {
                "acknowledgement",
                "acknowledgements",
                "acknowledgment",
                "acknowledgments",
            }:
                article["back"]["acknowledgements"].append({
                    "title": heading_text,
                    "source": block.get("source"),
                    "content": [],
                    "review_required": True,
                })
                current_section = article["back"]["acknowledgements"][-1]

            else:
                article["body"].append(current_section)

            continue

        caption_type = classify_caption(text)

        if caption_type == "figure_caption":
            item = {
                "type": caption_type,
                "text": text,
                "source": block.get("source"),
                "images": [],
                "review_required": True,
            }
            article["figures"].append(item)

        elif caption_type == "table_caption":
            item = {
                "type": caption_type,
                "text": text,
                "source": block.get("source"),
                "review_required": True,
            }
            article["tables"].append(item)

        elif caption_type == "source_note":
            item = {
                "type": caption_type,
                "text": text,
                "source": block.get("source"),
                "review_required": True,
            }

        elif category == "list":
            item = {
                "type": "list",
                "text": text,
                "source": block.get("source"),
                "review_required": True,
            }

        elif category == "table" or block.get("pandoc_type") == "Table":
            item = {
                "type": "table",
                "text": text,
                "source": block.get("source"),
                "review_required": True,
            }
            article["tables"].append(item)

        elif block.get("pandoc_type") in {"Para", "Plain"}:
            item = {
                "type": "paragraph",
                "text": text,
                "source": block.get("source"),
            }

        else:
            item = {
                "type": "other",
                "pandoc_type": block.get("pandoc_type"),
                "text": text,
                "source": block.get("source"),
                "review_required": True,
            }

        if current_section is not None:
            current_section["content"].append(item)
        else:
            article["unassigned"].append(item)

    if translation_start is not None:
        article["front"]["translations"].append(
            build_translation(blocks, translation_content_start)
        )

        table_block = blocks[translation_start]
        article["front"]["metadata_candidates"].append({
            "kind": "translated_article_metadata_table",
            "language": "hr",
            "text": table_block.get("text", ""),
            "source": table_block.get("source"),
            "review_required": True,
        })

    article["image_assets"] = collect_assets(blocks)

    article["visual_assets_note"] = (
        "Pandoc JSON contains only the two Creative Commons logo images "
        "in the metadata tables. The six figure/graph captions have no "
        "associated Image nodes in this source."
    )

    article["source_inventory"] = {
        "top_level_blocks": len(blocks),
        "all_discovered_blocks": parsed.get("summary", {}).get(
            "all_discovered_blocks"
        ),
        "nested_blocks": parsed.get("summary", {}).get("nested_blocks"),
    }

    article["statistics"] = {
        "top_level_blocks": len(blocks),
        "authors": len(article["front"]["authors"]),
        "abstracts": len(article["front"]["abstracts"]),
        "keyword_sets": len(article["front"]["keywords"]),
        "translations": len(article["front"]["translations"]),
        "translated_authors": sum(
            len(translation["authors"])
            for translation in article["front"]["translations"]
        ),
        "translated_abstracts": sum(
            bool(translation["abstract"])
            for translation in article["front"]["translations"]
        ),
        "translated_keyword_sets": sum(
            len(translation["keywords"])
            for translation in article["front"]["translations"]
        ),
        "sections": len(article["body"]),
        "references": len(article["back"]["references"]),
        "acknowledgements": len(article["back"]["acknowledgements"]),
        "figure_captions": len(article["figures"]),
        "image_assets": len(article["image_assets"]),
        "tables": len(article["tables"]),
        "unassigned_body_items": len(article["unassigned"]),
        "metadata_fields_found": len(article["metadata"]["fields"]),
    }

    return article


def main():
    parser = argparse.ArgumentParser(
        description="Build a hierarchical article model from parsed Pandoc JSON."
    )
    parser.add_argument(
        "input",
        help="Path to the *_parsed.json file",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output JSON path",
    )

    args = parser.parse_args()

    input_path = Path(args.input)

    output_path = (
        Path(args.output)
        if args.output
        else input_path.with_name(
            f"{input_path.stem.replace('_parsed', '')}_article.json"
        )
    )

    with input_path.open("r", encoding="utf-8") as file:
        parsed = json.load(file)

    article = build_article(parsed)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(
            article,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print("Article structure built successfully.")
    print(f"Output saved to: {output_path}")
    print("Statistics:")

    for key, value in article["statistics"].items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()

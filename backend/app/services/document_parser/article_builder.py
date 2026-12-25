
"""
Izgradnja hijerarhijske strukture clanka iz izlaza Pandoc parsera.

Modul ne generira JATS XML. Cuva izvorne Pandoc blokove i grupira ih
u privremeni model clanka koji ce kasnije koristiti urednicko sucelje.
"""

import argparse
import json
import re
from pathlib import Path


MODEL_VERSION = "0.6.0"


def normalize_text(value):
    """Normalizira tekst za usporedbu."""
    return re.sub(r"\s+", " ", value or "").strip()


def is_top_level(block):
    """Provjerava nalazi li se blok na glavnoj razini dokumenta."""
    return bool(re.fullmatch(r"blocks\[\d+\]", block.get("path", "")))


def has_category(block, *categories):
    """Provjerava pripada li blok jednoj od kategorija."""
    return block.get("classification") in categories


def language_from_label(text):
    """Odreduje jezik prema oznaci sazetka ili kljucnih rijeci."""
    value = normalize_text(text).casefold()

    if value in {"abstract", "key words:", "keywords:"}:
        return "en"

    if value in {
        "sažetak",
        "sažetak:",
        "ključne riječi:",
        "kljucne rijeci:",
    }:
        return "hr"

    return None


def classify_title(block):
    """Prepoznaje naslov clanka."""
    text = normalize_text(block.get("text"))

    return (
        has_category(
            block,
            "article_title",
            "section_heading_candidate",
        )
        and not re.match(r"^\d+(?:\.\d+)*\.?\s", text)
    )


def classify_caption(text):
    """Prepoznaje oznake slika, grafikona, tablica i izvora."""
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
    """Stvara metapodatkovni element i cuva izvor."""
    item = {
        "text": block.get("text", ""),
        "source": block.get("source"),
        "review_required": True,
    }

    if language:
        item["language"] = language

    return item


def split_keywords(text):
    """Dijeli niz kljucnih rijeci na pojedinacne elemente."""
    value = normalize_text(text)

    value = re.sub(
        r"^(keywords?|key\s+words?|ključne riječi|kljucne rijeci)\s*:\s*",
        "",
        value,
        flags=re.IGNORECASE,
    )

    if not value:
        return []

    parts = re.split(r"[;,\n]+", value)

    return [
        part.strip(" \t\r\n.;")
        for part in parts
        if part.strip(" \t\r\n.;")
    ]


def build_keyword_set(block, language):
    """Stvara skup kljucnih rijeci uz izvorni tekst."""
    original_text = block.get("text", "")

    return {
        "text": original_text,
        "source_text": original_text,
        "items": [
            {
                "text": keyword,
                "language": language,
                "source": block.get("source"),
                "review_required": True,
            }
            for keyword in split_keywords(original_text)
        ],
        "language": language,
        "source": block.get("source"),
        "review_required": True,
    }


def extract_metadata(blocks):
    """Izdvaja bibliografske podatke iz prve tablice."""
    first_table = next(
        (block for block in blocks if block.get("pandoc_type") == "Table"),
        None,
    )

    if not first_table:
        return {"fields": {}, "source": None}

    text = normalize_text(first_table.get("text", ""))
    fields = {}

    patterns = {
        "doi": (
            r"(https?://doi\.org/.*?)(?=Creative Commons|"
            r"Original scientific|$)"
        ),
        "received_date": (
            r"Received:\s*([^.]*(?:\.\s*\d+\.)?\s*\d{4}\.)"
        ),
        "accepted_date": (
            r"Accepted:\s*([^.]*(?:\.\s*\d+\.)?\s*\d{4}\.)"
        ),
    }

    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            fields[key] = match.group(1).strip()

    article_type = re.search(
        r"(Original\s+scientific\s+paper)",
        text,
        re.IGNORECASE,
    )

    if article_type:
        fields["article_type"] = article_type.group(1)

    license_match = re.search(
        r"(Creative Commons Attribution\s*[–-]\s*"
        r"NonCommercial\s*4\.0\s+International License)",
        text,
        re.IGNORECASE,
    )

    if license_match:
        fields["license"] = license_match.group(1)

    return {
        "fields": fields,
        "source": first_table.get("source"),
    }


def looks_like_affiliation(text):
    """Prepoznaje tipicne oznake akademske afilijacije."""
    value = normalize_text(text).casefold()

    indicators = (
        "e-mail:",
        "email:",
        "university",
        "faculty",
        "sveučilište",
        "fakultet",
        "institut",
        "department",
        "postdoctoral",
        "professor",
        "asistent",
        "poslijedoktor",
        "primorska",
        "opatija",
        "croatia",
        "hrvatska",
    )

    return any(marker in value for marker in indicators)


def looks_like_person_name(text):
    """Prepoznaje zapis osobnog imena."""
    value = normalize_text(text)

    if not value or any(char.isdigit() for char in value):
        return False

    if "@" in value or ":" in value or ";" in value:
        return False

    words = value.split()

    if not 2 <= len(words) <= 4:
        return False

    for word in words:
        if not re.fullmatch(r"[^\W\d_]+(?:[-'][^\W\d_]+)*", word):
            return False

    return True


def parse_affiliation(block, language=None):
    """Izdvaja institucije, adresu i kontakt iz afilijacije."""
    raw_text = block.get("text", "")
    text = normalize_text(raw_text)

    email_match = re.search(
        r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
        text,
        re.IGNORECASE,
    )
    email = email_match.group(0) if email_match else None

    without_email = text

    if email:
        without_email = without_email.replace(email, " ")

    without_email = re.sub(
        r"\b(e-mail|email)\s*:\s*",
        "",
        without_email,
        flags=re.IGNORECASE,
    )

    components = [
        part.strip(" ,;.")
        for part in re.split(r"[,;\n]+", without_email)
        if part.strip(" ,;.")
    ]

    institution_markers = (
        "university",
        "faculty",
        "sveučilište",
        "fakultet",
        "institut",
        "institute",
        "college",
    )

    department_markers = (
        "department",
        "odjel",
        "katedra",
        "odsjek",
    )

    country_markers = ("croatia", "hrvatska")

    institutions = []
    departments = []
    country = None
    city = None
    postal_code = None

    academic_title = next(
        (
            component
            for component in components
            if re.sub(r"[^a-z]", "", component.casefold())
            in {"phd", "ma", "msc", "dsc"}
        ),
        None,
    )

    position_markers = (
        "postdoctoral",
        "teaching assistant",
        "professor",
        "assistant professor",
        "associate professor",
        "researcher",
    )

    position = next(
        (
            component
            for component in components
            if any(
                marker in component.casefold()
                for marker in position_markers
            )
        ),
        None,
    )

    for component in components:
        lowered = component.casefold()

        if any(marker in lowered for marker in institution_markers):
            institutions.append(component)

        if any(marker in lowered for marker in department_markers):
            departments.append(component)

        if country is None and any(
            marker in lowered for marker in country_markers
        ):
            country = component

        postal_match = re.search(r"\b(\d{5})\s+(.+)$", component)

        if postal_match:
            postal_code = postal_match.group(1)
            city = postal_match.group(2).strip()

    address_parts = [
        component
        for component in components
        if component not in institutions
        and component not in departments
        and component not in {country, academic_title, position}
        and not re.search(r"\b\d{5}\s+", component)
    ]

    address = ", ".join(address_parts) or None

    item = {
        "text": raw_text,
        "raw_text": raw_text,
        "email": email,
        "academic_title": academic_title,
        "position": position,
        "institution": institutions[0] if institutions else None,
        "institutions": institutions,
        "department": departments[0] if departments else None,
        "departments": departments,
        "address": address,
        "postal_code": postal_code,
        "city": city,
        "country": country,
        "components": components,
        "source": block.get("source"),
        "review_required": True,
    }

    if language:
        item["language"] = language

    return item


def is_metadata_table(block, reference_text=None):
    """Prepoznaje bibliografske tablice i njihove duplikate."""
    if block.get("pandoc_type") != "Table":
        return False

    text = normalize_text(block.get("text", "")).casefold()

    if not text:
        return False

    reference = normalize_text(reference_text or "").casefold()

    if reference and text == reference:
        return True

    markers = (
        bool(re.search(r"https?://doi\.org/", text)),
        "received:" in text,
        "accepted:" in text,
        "creative commons" in text,
        "original scientific paper" in text,
    )

    return sum(markers) >= 3


def find_translation_start(blocks, references_start, metadata_text=None):
    """Nalazi stvarnu tablicu prijevoda iza literature."""
    if references_start is None:
        return None

    for index in range(references_start + 1, len(blocks)):
        block = blocks[index]

        if block.get("pandoc_type") != "Table":
            continue

        if is_metadata_table(block, metadata_text):
            continue

        return index

    return None


def walk_nodes(value, path="source"):
    """Rekurzivno prolazi kroz Pandoc stablo."""
    if isinstance(value, dict):
        node_type = value.get("t")

        if node_type:
            yield path, value

        for key, child in value.items():
            yield from walk_nodes(child, f"{path}.{key}")

    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_nodes(child, f"{path}[{index}]")


def collect_assets(blocks, metadata_table_indices=None):
    """Prikuplja slike i oznacava mogucu ulogu."""
    assets = []
    metadata_table_indices = metadata_table_indices or set()

    for block_index, block in enumerate(blocks):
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

            alt_parts = []

            for part in content[1]:
                if isinstance(part, dict):
                    if part.get("t") == "Str":
                        alt_parts.append(part.get("c", ""))
                    elif part.get("t") == "Space":
                        alt_parts.append(" ")

            is_metadata_asset = block_index in metadata_table_indices

            assets.append({
                "alt": "".join(alt_parts),
                "target": target[0] if target else None,
                "title": target[1] if len(target) > 1 else None,
                "attributes": attributes,
                "source_path": block.get("path"),
                "node_path": node_path,
                "role_candidate": (
                    "metadata_asset"
                    if is_metadata_asset
                    else "article_image"
                ),
                "is_metadata_asset": is_metadata_asset,
                "review_required": True,
            })

    return assets


def build_author(block, language="en"):
    """Stvara zapis autora."""
    return {
        "name": block.get("text", ""),
        "affiliations": [],
        "source": block.get("source"),
        "language": language,
        "review_required": True,
    }


def build_translation(blocks, start_index):
    """Grupira hrvatske metapodatke i autore."""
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
        block
        for block in blocks[start_index:]
        if normalize_text(block.get("text"))
    ]

    if not content:
        return translation

    translation["article_title"] = make_metadata_item(
        content[0],
        "hr",
    )

    pending_author = None

    for block in content[1:]:
        category = block.get("classification")
        text = normalize_text(block.get("text"))

        if language_from_label(text) == "hr":
            if pending_author:
                translation["authors"].append(pending_author)
                pending_author = None

            continue

        if category in {
            "translated_abstract_heading",
            "abstract_heading",
        }:
            if pending_author:
                translation["authors"].append(pending_author)
                pending_author = None

            translation["metadata_candidates"].append({
                "kind": "abstract_heading",
                "text": block.get("text", ""),
                "language": "hr",
                "source": block.get("source"),
            })

        elif category in {
            "translated_abstract",
            "abstract_text",
        }:
            translation["abstract"] = make_metadata_item(block, "hr")

        elif category in {
            "translated_keywords",
            "keywords",
        }:
            translation["keywords"].append(
                build_keyword_set(block, "hr")
            )

        else:
            is_affiliation = (
                category in {
                    "translated_affiliation",
                    "affiliation",
                }
                or looks_like_affiliation(text)
            )

            is_author = (
                category in {
                    "translated_author",
                    "author",
                }
                or (
                    category == "other"
                    and looks_like_person_name(text)
                )
            )

            if is_affiliation:
                if pending_author:
                    pending_author["affiliations"].append(
                        parse_affiliation(block, "hr")
                    )
                else:
                    translation["metadata_candidates"].append({
                        "kind": "unmatched_affiliation_candidate",
                        **parse_affiliation(block, "hr"),
                    })

            elif is_author:
                if pending_author:
                    translation["authors"].append(pending_author)

                pending_author = build_author(block, "hr")

            else:
                translation["metadata_candidates"].append({
                    "kind": "unclassified_translation_metadata",
                    **make_metadata_item(block, "hr"),
                })

    if pending_author:
        translation["authors"].append(pending_author)

    return translation


def parse_section_heading(text):
    """Odreduje razinu numeriranog poglavlja."""
    heading_text = normalize_text(text)

    match = re.match(
        r"^(\d+(?:\.\d+)*)\.?\s+",
        heading_text,
    )

    if not match:
        return {
            "number": None,
            "level": 1,
            "title": heading_text,
        }

    number = match.group(1)

    return {
        "number": number,
        "level": number.count(".") + 1,
        "title": heading_text,
    }


def create_section(block):
    """Stvara poglavlje s prostorom za potpoglavlja."""
    parsed_heading = parse_section_heading(block.get("text", ""))

    return {
        "title": parsed_heading["title"],
        "number": parsed_heading["number"],
        "level": parsed_heading["level"],
        "content": [],
        "subsections": [],
        "source": block.get("source"),
        "review_required": True,
    }


def is_acknowledgements_heading(text):
    """Prepoznaje naslov zahvala."""
    value = normalize_text(text).casefold()

    return value in {
        "acknowledgement",
        "acknowledgements",
        "acknowledgment",
        "acknowledgments",
        "zahvala",
        "zahvale",
    }


def append_to_section_stack(section, stack, body):
    """Dodaje poglavlje na odgovarajucu razinu hijerarhije."""
    level = section["level"]

    while stack and stack[-1]["level"] >= level:
        stack.pop()

    if stack:
        stack[-1]["subsections"].append(section)
    else:
        body.append(section)

    stack.append(section)


def create_body_item(block, caption_type=None):
    """Pretvara blok u element tijela clanka."""
    text = block.get("text", "")
    pandoc_type = block.get("pandoc_type")

    if caption_type == "figure_caption":
        return {
            "type": "figure_caption",
            "text": text,
            "source": block.get("source"),
            "images": [],
            "review_required": True,
        }

    if caption_type == "table_caption":
        return {
            "type": "table_caption",
            "text": text,
            "source": block.get("source"),
            "review_required": True,
        }

    if caption_type == "source_note":
        return {
            "type": "source_note",
            "text": text,
            "source": block.get("source"),
            "review_required": True,
        }

    if has_category(block, "list"):
        return {
            "type": "list",
            "text": text,
            "source": block.get("source"),
            "review_required": True,
        }

    if has_category(block, "table") or pandoc_type == "Table":
        return {
            "type": "table",
            "text": text,
            "source": block.get("source"),
            "review_required": True,
        }

    if pandoc_type in {"Para", "Plain"}:
        return {
            "type": "paragraph",
            "text": text,
            "source": block.get("source"),
            "review_required": True,
        }

    return {
        "type": "other",
        "pandoc_type": pandoc_type,
        "text": text,
        "source": block.get("source"),
        "review_required": True,
    }


def build_table_inventory(blocks, metadata_table_indices):
    """Izraduje inventar tablica bez izmisljanja sadrzaja."""
    inventory = []

    for index, block in enumerate(blocks):
        if block.get("pandoc_type") != "Table":
            continue

        is_metadata = index in metadata_table_indices

        inventory.append({
            "source_index": block.get("source_index", index),
            "text": block.get("text", ""),
            "source": block.get("source"),
            "role_candidate": (
                "metadata_table"
                if is_metadata
                else "article_table"
            ),
            "is_metadata_table": is_metadata,
            "review_required": True,
        })

    return inventory


def build_article(parsed):
    """Gradi model clanka s hijerarhijom poglavlja."""
    blocks = [
        block
        for block in parsed.get("blocks", [])
        if is_top_level(block)
    ]

    meaningful_categories = {
        block.get("classification")
        for block in blocks
        if block.get("classification")
        not in {None, "", "unclassified", "other"}
    }

    if blocks and not meaningful_categories:
        raise ValueError(
            "Input JSON is not classified. Run classification.py first."
        )

    article = {
        "model_version": MODEL_VERSION,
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
        "table_inventory": [],
        "image_assets": [],
        "unassigned": [],
    }

    first_table_index = next(
        (
            index
            for index, block in enumerate(blocks)
            if block.get("pandoc_type") == "Table"
        ),
        None,
    )

    metadata_table_indices = set()
    first_table_text = None

    if first_table_index is not None:
        first_table = blocks[first_table_index]
        first_table_text = normalize_text(first_table.get("text", ""))
        metadata_table_indices.add(first_table_index)

    for index, block in enumerate(blocks):
        if index == first_table_index:
            continue

        if is_metadata_table(block, first_table_text):
            metadata_table_indices.add(index)

    first_author_index = next(
        (
            index
            for index, block in enumerate(blocks)
            if has_category(block, "author", "author_candidate")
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
            "confidence": title_block.get("confidence", "medium"),
        }

    # obraduje autore i njihove afilijacije
    pending_author = None

    for block in blocks:
        if has_category(block, "author", "author_candidate"):
            if pending_author:
                article["front"]["authors"].append(pending_author)

            pending_author = build_author(block, "en")

        elif has_category(
            block,
            "affiliation",
            "affiliation_candidate",
        ):
            if pending_author:
                pending_author["affiliations"].append(
                    parse_affiliation(block, "en")
                )

    if pending_author:
        article["front"]["authors"].append(pending_author)

    references_start = next(
        (
            index
            for index, block in enumerate(blocks)
            if has_category(block, "references_heading")
        ),
        None,
    )

    translation_start = find_translation_start(
        blocks,
        references_start,
        first_table_text,
    )

    translation_content_start = (
        translation_start + 1
        if translation_start is not None
        else None
    )

    if translation_start is not None:
        metadata_table_indices.add(translation_start)

    # izdvaja sazetak i kljucne rijeci
    active_language = None

    for index, block in enumerate(blocks):
        if references_start is not None and index >= references_start:
            break

        category = block.get("classification")
        text = block.get("text", "")

        if has_category(
            block,
            "abstract_heading",
            "translated_abstract_heading",
        ):
            active_language = language_from_label(text)

            article["front"]["metadata_candidates"].append({
                "kind": "abstract_heading",
                "text": text,
                "language": active_language,
                "source": block.get("source"),
            })

        elif has_category(
            block,
            "abstract_text",
            "translated_abstract",
        ):
            article["front"]["abstracts"].append(
                make_metadata_item(block, active_language)
            )

        elif has_category(
            block,
            "keywords",
            "translated_keywords",
        ):
            normalized = normalize_text(text).casefold()

            language = (
                "hr"
                if normalized.startswith(
                    ("ključne riječi:", "kljucne rijeci:")
                )
                else "en"
            )

            article["front"]["keywords"].append(
                build_keyword_set(block, language)
            )

    # gradi tijelo clanka i hijerarhiju poglavlja
    in_references = False
    section_stack = []
    current_content = None

    for index, block in enumerate(blocks):
        category = block.get("classification")
        text = block.get("text", "")
        normalized = normalize_text(text)

        if index in metadata_table_indices:
            continue

        if index == title_index:
            continue

        if has_category(block, "references_heading"):
            in_references = True
            section_stack = []
            current_content = None
            continue

        if (
            translation_start is not None
            and index >= translation_start
        ):
            break

        if in_references:
            if has_category(block, "reference", "reference_candidate"):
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

        if has_category(
            block,
            "author",
            "author_candidate",
            "affiliation",
            "affiliation_candidate",
            "abstract_heading",
            "translated_abstract_heading",
            "abstract_text",
            "translated_abstract",
            "keywords",
            "translated_keywords",
        ):
            continue

        if has_category(
            block,
            "section_heading",
            "section_heading_candidate",
        ):
            if is_acknowledgements_heading(normalized):
                acknowledgements_section = {
                    "title": normalized,
                    "content": [],
                    "source": block.get("source"),
                    "review_required": True,
                }

                article["back"]["acknowledgements"].append(
                    acknowledgements_section
                )

                section_stack = []
                current_content = acknowledgements_section["content"]
                continue

            section = create_section(block)

            append_to_section_stack(
                section,
                section_stack,
                article["body"],
            )

            current_content = section["content"]
            continue

        caption_type = classify_caption(text)
        item = create_body_item(block, caption_type)

        if caption_type == "figure_caption":
            article["figures"].append(item)

        elif caption_type == "table_caption":
            article["tables"].append(item)

        elif item["type"] == "table":
            article["tables"].append(item)

        if current_content is not None:
            current_content.append(item)
        else:
            article["unassigned"].append(item)

    if translation_start is not None:
        article["front"]["translations"].append(
            build_translation(
                blocks,
                translation_content_start,
            )
        )

        table_block = blocks[translation_start]

        article["front"]["metadata_candidates"].append({
            "kind": "translated_article_metadata_table",
            "language": "hr",
            "text": table_block.get("text", ""),
            "source": table_block.get("source"),
            "review_required": True,
        })

    discovered_assets = collect_assets(
        blocks,
        metadata_table_indices,
    )

    unique_assets = []
    seen_assets = set()

    for asset in discovered_assets:
        asset_key = (
            normalize_text(asset.get("target", "")),
            normalize_text(asset.get("alt", "")).casefold(),
        )

        if asset_key in seen_assets and asset.get("is_metadata_asset"):
            continue

        seen_assets.add(asset_key)
        unique_assets.append(asset)

    article["image_assets"] = unique_assets

    article["table_inventory"] = build_table_inventory(
        blocks,
        metadata_table_indices,
    )

    article["visual_assets_note"] = (
        "Image nodes are collected from the Pandoc source. "
        "Figure captions are not automatically linked to images."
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
        "individual_keywords": sum(
            len(keyword_set["items"])
            for keyword_set in article["front"]["keywords"]
        ),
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
        "translated_individual_keywords": sum(
            len(keyword_set["items"])
            for translation in article["front"]["translations"]
            for keyword_set in translation["keywords"]
        ),
        "sections": len(article["body"]),
        "subsections": sum(
            count_subsections(section)
            for section in article["body"]
        ),
        "references": len(article["back"]["references"]),
        "acknowledgements": len(
            article["back"]["acknowledgements"]
        ),
        "figure_captions": len(article["figures"]),
        "image_assets": len(article["image_assets"]),
        "metadata_images": sum(
            asset["is_metadata_asset"]
            for asset in article["image_assets"]
        ),
        "article_image_candidates": sum(
            asset["role_candidate"] == "article_image"
            for asset in article["image_assets"]
        ),
        "tables": len(article["tables"]),
        "discovered_tables": len(article["table_inventory"]),
        "metadata_tables": sum(
            table["is_metadata_table"]
            for table in article["table_inventory"]
        ),
        "article_table_candidates": sum(
            table["role_candidate"] == "article_table"
            for table in article["table_inventory"]
        ),
        "unassigned_body_items": len(article["unassigned"]),
        "metadata_fields_found": len(article["metadata"]["fields"]),
    }

    return article


def count_subsections(section):
    """Broji sva potpoglavlja u hijerarhiji."""
    children = section.get("subsections", [])

    return len(children) + sum(
        count_subsections(child)
        for child in children
    )


def main():
    parser = argparse.ArgumentParser(
        description="Build a hierarchical article model from classified JSON."
    )

    parser.add_argument(
        "input",
        help="Path to the *_classified.json file",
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
            f"{input_path.stem.replace('_classified', '')}_article.json"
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

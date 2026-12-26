
"""generira jats xml iz strukturiranog modela clanka."""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from lxml import etree


GENERATOR_VERSION = "0.4.0"
SUPPORTED_MODEL_VERSION = "0.6.0"

XML_NS = "http://www.w3.org/XML/1998/namespace"
XLINK_NS = "http://www.w3.org/1999/xlink"

NSMAP = {
    "xlink": XLINK_NS,
}


def clean_text(value: Any) -> str:
    """normalizira ulazni tekst."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def get_text(value: Any) -> str:
    """izvlaci tekst iz modela ili jednostavne vrijednosti."""
    if isinstance(value, dict):
        return clean_text(value.get("text", ""))
    return clean_text(value)


def add_text_element(parent, tag: str, value: Any, **attributes):
    """dodaje tekstualni xml element."""
    text = clean_text(value)
    if not text:
        return None

    element = etree.SubElement(parent, tag, **attributes)
    element.text = text
    return element


def normalize_doi(value: Any) -> str:
    """uklanja url prefiks iz doi vrijednosti."""
    doi = clean_text(value)
    doi = re.sub(
        r"^https?://(dx\.)?doi\.org/",
        "",
        doi,
        flags=re.IGNORECASE,
    )
    return doi.rstrip("/")


def parse_date(value: Any) -> tuple[str, str, str] | None:
    """izdvaja dan mjesec i godinu iz datuma."""
    text = clean_text(value)
    if not text:
        return None

    match = re.search(
        r"(?<!\d)(\d{1,2})[./-]\s*(\d{1,2})[./-]\s*(\d{4})(?!\d)",
        text,
    )
    if match:
        day, month, year = match.groups()
        return day.zfill(2), month.zfill(2), year

    match = re.search(r"(?<!\d)(\d{4})(?!\d)", text)
    if match:
        return "", "", match.group(1)

    return None


def add_date(parent, date_type: str, value: Any):
    """dodaje strukturirani datum."""
    parsed = parse_date(value)
    if not parsed:
        return None

    day, month, year = parsed

    date_element = etree.SubElement(
        parent,
        "date",
        attrib={"date-type": date_type},
    )

    if day:
        add_text_element(date_element, "day", day)
    if month:
        add_text_element(date_element, "month", month)

    add_text_element(date_element, "year", year)
    return date_element


def validate_journal_metadata(journal: dict[str, Any]):
    """provjerava obvezne podatke o casopisu."""
    required = {
        "journal_id": "identifikator casopisa",
        "issn": "issn casopisa",
    }

    missing = [
        label
        for key, label in required.items()
        if not clean_text(journal.get(key))
    ]

    if missing:
        raise ValueError(
            "Missing required journal metadata: "
            + ", ".join(missing)
        )


def add_journal_meta(front, journal: dict[str, Any]):
    """dodaje metapodatke casopisa."""
    validate_journal_metadata(journal)

    journal_meta = etree.SubElement(front, "journal-meta")

    add_text_element(
        journal_meta,
        "journal-id",
        journal["journal_id"],
        **{
            "journal-id-type": journal.get(
                "journal_id_type",
                "publisher-id",
            )
        },
    )

    journal_title = clean_text(journal.get("journal_title"))
    if journal_title:
        title_group = etree.SubElement(
            journal_meta,
            "journal-title-group",
        )
        add_text_element(
            title_group,
            "journal-title",
            journal_title,
        )

    add_text_element(
        journal_meta,
        "issn",
        journal["issn"],
        **{
            "publication-format": journal.get(
                "issn_format",
                "electronic",
            )
        },
    )

    publisher = clean_text(journal.get("publisher"))
    if publisher:
        publisher_element = etree.SubElement(
            journal_meta,
            "publisher",
        )
        add_text_element(
            publisher_element,
            "publisher-name",
            publisher,
        )


def split_author_name(value: Any) -> tuple[str, str]:
    """rastavlja ime autora na ime i prezime."""
    name = clean_text(value)
    if not name:
        return "", ""

    parts = name.split()
    if len(parts) == 1:
        return "", parts[0]

    return " ".join(parts[:-1]), parts[-1]


def get_affiliation_institutions(
    affiliation: dict[str, Any],
) -> list[str]:
    """prikuplja sve institucije bez ponavljanja."""
    institutions = affiliation.get("institutions", [])

    if isinstance(institutions, str):
        institutions = [institutions]

    result = []
    seen = set()

    candidates = list(institutions or [])

    if not candidates:
        candidates.append(affiliation.get("institution"))

    for candidate in candidates:
        institution = clean_text(candidate)
        normalized = institution.casefold()

        if institution and normalized not in seen:
            result.append(institution)
            seen.add(normalized)

    return result


def get_affiliation_departments(
    affiliation: dict[str, Any],
) -> list[str]:
    """prikuplja odjele i odsjeke afiliacije."""
    departments = affiliation.get("departments", [])

    if isinstance(departments, str):
        departments = [departments]

    result = []
    seen = set()

    candidates = list(departments or [])

    if not candidates and affiliation.get("department"):
        candidates.append(affiliation["department"])

    for candidate in candidates:
        department = clean_text(candidate)
        normalized = department.casefold()

        if department and normalized not in seen:
            result.append(department)
            seen.add(normalized)

    return result


def add_affiliation(parent, affiliation: dict[str, Any], aff_id: str):
    """dodaje sve institucije i adresu afiliacije."""
    aff = etree.SubElement(
        parent,
        "aff",
        id=aff_id,
    )

    institutions = get_affiliation_institutions(affiliation)

    for institution in institutions:
        add_text_element(
            aff,
            "institution",
            institution,
        )

    for department in get_affiliation_departments(affiliation):
        add_text_element(
            aff,
            "institution",
            department,
            **{"content-type": "department"},
        )

    address_parts = [
        clean_text(affiliation.get("address")),
        clean_text(affiliation.get("postal_code")),
        clean_text(affiliation.get("city")),
        clean_text(affiliation.get("country")),
    ]

    address_text = ", ".join(
        part for part in address_parts if part
    )

    if not address_text:
        address_text = clean_text(affiliation.get("text"))

    add_text_element(
        aff,
        "addr-line",
        address_text,
    )

    email = clean_text(affiliation.get("email"))
    if email:
        add_text_element(
            aff,
            "email",
            email,
        )

    return aff


def add_authors(article_meta, authors: list[dict[str, Any]]):
    """dodaje autore i njihove afiliacije."""
    if not authors:
        return

    contrib_group = etree.SubElement(
        article_meta,
        "contrib-group",
    )

    affiliations = []
    affiliation_counter = 0

    for author in authors:
        contrib = etree.SubElement(
            contrib_group,
            "contrib",
            **{"contrib-type": "author"},
        )

        given_names, surname = split_author_name(
            author.get("name")
        )

        name_element = etree.SubElement(
            contrib,
            "name",
        )

        if surname:
            add_text_element(
                name_element,
                "surname",
                surname,
            )

        if given_names:
            add_text_element(
                name_element,
                "given-names",
                given_names,
            )

        for affiliation in author.get("affiliations", []):
            affiliation_counter += 1
            aff_id = f"aff{affiliation_counter}"

            xref = etree.SubElement(
                contrib,
                "xref",
                attrib={
                    "ref-type": "aff",
                    "rid": aff_id,
                },
            )
            xref.text = str(affiliation_counter)

            affiliations.append(
                (affiliation, aff_id)
            )

    for affiliation, aff_id in affiliations:
        add_affiliation(
            article_meta,
            affiliation,
            aff_id,
        )


def add_keywords(article_meta, keyword_groups):
    """dodaje grupe kljucnih rijeci."""
    for group in keyword_groups:
        items = group.get("items", [])
        if not items:
            continue

        attributes = {}
        language = clean_text(group.get("language"))

        if language:
            attributes[f"{{{XML_NS}}}lang"] = language

        kwd_group = etree.SubElement(
            article_meta,
            "kwd-group",
            attrib=attributes,
        )

        for item in items:
            add_text_element(
                kwd_group,
                "kwd",
                get_text(item),
            )


def add_translated_title(title_group, translation):
    """dodaje naslov na drugom jeziku."""
    title = get_text(
        translation.get("article_title")
    )

    if not title:
        return

    attributes = {}
    language = clean_text(
        translation.get("language")
    )

    if language:
        attributes[f"{{{XML_NS}}}lang"] = language

    translated_group = etree.SubElement(
        title_group,
        "trans-title-group",
        attrib=attributes,
    )

    add_text_element(
        translated_group,
        "trans-title",
        title,
    )


def add_abstract(article_meta, abstract, language=None):
    """dodaje sazetak na odgovarajucem jeziku."""
    text = get_text(abstract)
    if not text:
        return

    attributes = {}
    selected_language = clean_text(
        language or abstract.get("language")
    )

    if selected_language:
        attributes[f"{{{XML_NS}}}lang"] = selected_language

    abstract_element = etree.SubElement(
        article_meta,
        "abstract",
        attrib=attributes,
    )

    add_text_element(
        abstract_element,
        "p",
        text,
    )


def add_translated_abstract(article_meta, abstract, language):
    """dodaje prevedeni sazetak."""
    text = get_text(abstract)
    if not text:
        return

    attributes = {}
    selected_language = clean_text(language)

    if selected_language:
        attributes[f"{{{XML_NS}}}lang"] = selected_language

    abstract_element = etree.SubElement(
        article_meta,
        "trans-abstract",
        attrib=attributes,
    )

    add_text_element(
        abstract_element,
        "p",
        text,
    )


def add_permissions(article_meta, license_text):
    """dodaje podatke o licenci clanka."""
    if not license_text:
        return

    permissions = etree.SubElement(
        article_meta,
        "permissions",
    )

    license_element = etree.SubElement(
        permissions,
        "license",
    )

    add_text_element(
        license_element,
        "license-p",
        license_text,
    )


def add_front(article, model, journal, publication_year):
    """gradi prednji dio jats dokumenta."""
    front = etree.SubElement(
        article,
        "front",
    )

    add_journal_meta(
        front,
        journal,
    )

    article_meta = etree.SubElement(
        front,
        "article-meta",
    )

    metadata = model.get(
        "metadata",
        {},
    ).get("fields", {})

    front_data = model.get("front", {})

    doi = normalize_doi(
        metadata.get("doi")
    )

    if doi:
        add_text_element(
            article_meta,
            "article-id",
            doi,
            **{"pub-id-type": "doi"},
        )

    title_group = etree.SubElement(
        article_meta,
        "title-group",
    )

    title = get_text(
        front_data.get("article_title")
    )

    if not title:
        raise ValueError("Article title is missing.")

    add_text_element(
        title_group,
        "article-title",
        title,
    )

    translations = front_data.get(
        "translations",
        [],
    )

    for translation in translations:
        add_translated_title(
            title_group,
            translation,
        )

    add_authors(
        article_meta,
        front_data.get("authors", []),
    )

    pub_date = etree.SubElement(
        article_meta,
        "pub-date",
        attrib={"date-type": "pub"},
    )

    add_text_element(
        pub_date,
        "year",
        publication_year,
    )

    history = etree.SubElement(
        article_meta,
        "history",
    )

    add_date(
        history,
        "received",
        metadata.get("received_date"),
    )

    add_date(
        history,
        "accepted",
        metadata.get("accepted_date"),
    )

    if len(history) == 0:
        article_meta.remove(history)
        history = None

    if history is not None:
        pass

    add_permissions(
        article_meta,
        clean_text(metadata.get("license")),
    )

    for abstract in front_data.get("abstracts", []):
        add_abstract(
            article_meta,
            abstract,
        )

    for translation in translations:
        language = translation.get("language", "")
        abstract = translation.get("abstract")

        if abstract:
            add_translated_abstract(
                article_meta,
                abstract,
                language,
            )

    add_keywords(
        article_meta,
        front_data.get("keywords", []),
    )

    for translation in translations:
        add_keywords(
            article_meta,
            translation.get("keywords", []),
        )

    article_type = clean_text(
        metadata.get("article_type")
    )

    if article_type:
        custom_meta_group = etree.SubElement(
            article_meta,
            "custom-meta-group",
        )

        custom_meta = etree.SubElement(
            custom_meta_group,
            "custom-meta",
        )

        add_text_element(
            custom_meta,
            "meta-name",
            "hrcak-article-type",
        )

        add_text_element(
            custom_meta,
            "meta-value",
            article_type,
        )


def add_paragraph(parent, text):
    """dodaje odlomak ako sadrzi tekst."""
    value = clean_text(text)

    if not value:
        return None

    paragraph = etree.SubElement(
        parent,
        "p",
    )
    paragraph.text = value

    return paragraph


def add_list(parent, items):
    """dodaje jednostavnu listu odlomaka."""
    if not items:
        return

    list_element = etree.SubElement(
        parent,
        "list",
        attrib={"list-type": "bullet"},
    )

    for item in items:
        text = get_text(item)

        if not text:
            continue

        list_item = etree.SubElement(
            list_element,
            "list-item",
        )

        add_paragraph(
            list_item,
            text,
        )


def add_section_content(section, content, figure_captions):
    """dodaje sadrzaj sekcije i prati opise slika."""
    for item in content:
        item_type = clean_text(
            item.get("type")
        ).lower()

        text = get_text(item)

        if item_type in {
            "list",
            "bullet_list",
            "ordered_list",
        }:
            list_items = item.get("items", [])

            if list_items:
                add_list(
                    section,
                    list_items,
                )
            elif text:
                add_paragraph(
                    section,
                    text,
                )

        elif text:
            add_paragraph(
                section,
                text,
            )

            if item_type == "figure_caption":
                figure_captions.add(text)


def add_sections(parent, sections, counter=None, figure_captions=None):
    """rekurzivno dodaje sekcije i podsekcije."""
    if counter is None:
        counter = [0]

    if figure_captions is None:
        figure_captions = set()

    for section_data in sections:
        counter[0] += 1
        section_id = f"sec{counter[0]}"

        section = etree.SubElement(
            parent,
            "sec",
            id=section_id,
        )

        title = get_text(
            section_data.get("title")
        )

        if title:
            add_text_element(
                section,
                "title",
                title,
            )

        add_section_content(
            section,
            section_data.get("content", []),
            figure_captions,
        )

        add_sections(
            section,
            section_data.get("subsections", []),
            counter,
            figure_captions,
        )



def add_body(article, model):
    """Gradi glavni tekst i umece figure."""
    body = etree.SubElement(
        article,
        "body",
    )

    figure_captions = set()

    add_sections(
        body,
        model.get("body", []),
        figure_captions=figure_captions,
    )

    figure_counter = [len(body.findall(".//fig"))]

    for figure_data in model.get("figures", []):
        caption = get_text(figure_data)

        if not caption or caption in figure_captions:
            continue

        figure_counter[0] += 1

        add_figure(
            body,
            figure_data,
            figure_counter[0],
        )

        figure_captions.add(caption)

    return body



def add_acknowledgements(back, acknowledgements):
    """dodaje zahvale u zavrsni dio."""
    for acknowledgement in acknowledgements:
        ack = etree.SubElement(
            back,
            "ack",
        )

        title = clean_text(
            acknowledgement.get("title")
        )

        if title:
            add_text_element(
                ack,
                "title",
                title,
            )

        for item in acknowledgement.get("content", []):
            add_paragraph(
                ack,
                get_text(item),
            )


def add_references(back, references):
    """dodaje sve bibliografske jedinice bez preskakanja."""
    if not references:
        return 0

    ref_list = etree.SubElement(
        back,
        "ref-list",
    )

    add_text_element(
        ref_list,
        "title",
        "References",
    )

    for index, reference in enumerate(references, start=1):
        text = get_text(reference)

        ref = etree.SubElement(
            ref_list,
            "ref",
            id=f"ref{index}",
        )

        add_text_element(
            ref,
            "label",
            str(index),
        )

        citation = etree.SubElement(
            ref,
            "mixed-citation",
        )

        if text:
            citation.text = text

    return len(ref_list.findall("ref"))


def add_back(article, model):
    """gradi zavrsni dio clanka."""
    back_data = model.get(
        "back",
        {},
    )

    acknowledgements = back_data.get(
        "acknowledgements",
        [],
    )

    references = back_data.get(
        "references",
        [],
    )

    if not acknowledgements and not references:
        return None, 0

    back = etree.SubElement(
        article,
        "back",
    )

    add_acknowledgements(
        back,
        acknowledgements,
    )

    reference_count = add_references(
        back,
        references,
    )

    return back, reference_count


def validate_model(model):
    """provjerava osnovnu strukturu modela."""
    version = clean_text(
        model.get("model_version")
    )

    if version and version != SUPPORTED_MODEL_VERSION:
        raise ValueError(
            f"Unsupported model version: {version}. "
            f"Expected: {SUPPORTED_MODEL_VERSION}."
        )

    if not isinstance(model.get("front"), dict):
        raise ValueError("Article front section is missing.")

    if not isinstance(model.get("body"), list):
        raise ValueError("Article body must be a list.")

    if not isinstance(model.get("back", {}), dict):
        raise ValueError("Article back section is invalid.")


def generate_jats(
    model: dict[str, Any],
    journal: dict[str, Any],
    publication_year: str,
) -> etree._ElementTree:
    """generira jats xml stablo i provjerava broj referenci."""
    validate_model(model)
    validate_journal_metadata(journal)

    if not clean_text(publication_year):
        raise ValueError("Publication year is required.")

    if not re.fullmatch(r"\d{4}", clean_text(publication_year)):
        raise ValueError("Publication year must contain four digits.")

    article = etree.Element(
        "article",
        nsmap=NSMAP,
        attrib={
            "article-type": "research-article",
            "dtd-version": "1.1",
            f"{{{XML_NS}}}lang": "en",
        },
    )

    add_front(
        article,
        model,
        journal,
        publication_year,
    )

    add_body(
        article,
        model,
    )

    _, generated_reference_count = add_back(
        article,
        model,
    )

    source_references = model.get(
        "back",
        {},
    ).get("references", [])

    expected_reference_count = len(source_references)

    if generated_reference_count != expected_reference_count:
        raise ValueError(
            "Reference count mismatch: "
            f"expected {expected_reference_count}, "
            f"generated {generated_reference_count}."
        )

    return etree.ElementTree(article)


def load_json(path: Path) -> dict[str, Any]:
    """ucitava json model clanka."""
    with path.open(
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def save_xml(tree, output_path: Path):
    """sprema formatirani xml dokument."""
    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    tree.write(
        str(output_path),
        encoding="UTF-8",
        xml_declaration=True,
        pretty_print=True,
        doctype=(
            '<!DOCTYPE article PUBLIC '
            '"-//NLM//DTD JATS (Z39.96) Journal Publishing DTD v1.1 20151215//EN" '
            '"https://jats.nlm.nih.gov/publishing/1.1/JATS-journalpublishing1.dtd">'
        ),
    )


def add_figure(parent, item, figure_number):
    """Dodaje figuru, opis i povezane graficke datoteke."""
    caption = get_text(item)

    if not caption:
        return False

    graphics = item.get("graphics", [])

    if not graphics:
        add_paragraph(parent, caption)
        return False

    figure = etree.SubElement(
        parent,
        "fig",
        id=f"fig{figure_number}",
    )

    caption_element = etree.SubElement(
        figure,
        "caption",
    )

    add_text_element(
        caption_element,
        "p",
        caption,
    )

    for graphic in graphics:
        href = clean_text(
            graphic.get("href")
        )

        if not href:
            continue

        etree.SubElement(
            figure,
            "graphic",
            attrib={
                f"{{{XLINK_NS}}}href": href,
            },
        )

    return True


def add_section_content(section, content, figure_captions):
    """Dodaje sadrzaj sekcije i figure."""
    figure_counter = [0]

    for item in content:
        item_type = clean_text(
            item.get("type")
        ).lower()

        text = get_text(item)

        if item_type in {
            "list",
            "bullet_list",
            "ordered_list",
        }:
            add_list(
                section,
                item.get("items", []),
            )

        elif item_type == "figure_caption":
            figure_counter[0] += 1

            add_figure(
                section,
                item,
                figure_counter[0],
            )

            if text:
                figure_captions.add(text)

        elif text:
            add_paragraph(
                section,
                text,
            )


def main():
    """obraduje argumente naredbenog retka."""
    parser = argparse.ArgumentParser(
        description="Generate JATS 1.1 XML from article model."
    )

    parser.add_argument(
        "input",
        type=Path,
        help="Path to article model JSON.",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=Path("pandoc-output.xml"),
        help="Output XML file.",
    )

    parser.add_argument(
        "--journal-id",
        required=True,
        help="Journal identifier.",
    )

    parser.add_argument(
        "--issn",
        required=True,
        help="Journal ISSN.",
    )

    parser.add_argument(
        "--journal-title",
        default="",
        help="Journal title.",
    )

    parser.add_argument(
        "--publisher",
        default="",
        help="Publisher name.",
    )

    parser.add_argument(
        "--publication-year",
        required=True,
        help="Article publication year.",
    )

    args = parser.parse_args()

    if re.fullmatch(r"STVARNI_.*|PLACEHOLDER", args.issn, re.IGNORECASE):
        parser.error("--issn must contain the journal's real ISSN.")

    if not re.fullmatch(r"\d{4}", args.publication_year):
        parser.error("--publication-year must be a four-digit year.")

    journal = {
        "journal_id": args.journal_id,
        "issn": args.issn,
        "journal_title": args.journal_title,
        "publisher": args.publisher,
    }

    try:
        model = load_json(args.input)

        tree = generate_jats(
            model,
            journal,
            args.publication_year,
        )

        save_xml(
            tree,
            args.output,
        )

        reference_count = len(
            tree.findall(".//ref")
        )

        affiliation_count = len(
            tree.findall(".//aff")
        )

        print("JATS generation completed successfully.")
        print(f"Generator version: {GENERATOR_VERSION}")
        print(f"Affiliations generated: {affiliation_count}")
        print(f"References generated: {reference_count}")
        print(f"Output saved to: {args.output}")

    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        parser.exit(
            1,
            f"JATS generation failed: {error}\n",
        )


if __name__ == "__main__":
    main()
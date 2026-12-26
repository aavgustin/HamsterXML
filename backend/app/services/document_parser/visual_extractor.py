
"""
Izdvajanje grafikona i slika iz DOCX paketa.
"""

import json
import re
import zipfile
from pathlib import Path
from posixpath import dirname, join, normpath
from urllib.parse import unquote
from xml.etree import ElementTree as ET


PARSER_VERSION = "0.2.0"

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

REL_ID = (
    "{http://schemas.openxmlformats.org/officeDocument/2006/"
    "relationships}id"
)


def normalize_text(value):
    """Normalizira tekst i uklanja visestruke razmake."""
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_caption(value):
    """Normalizira natpis za usporedbu i grupiranje."""
    text = normalize_text(value)
    text = re.sub(r"\s*:\s*", ": ", text)
    text = re.sub(r"\s*\.\s*", ". ", text)
    return normalize_text(text).casefold()


def read_relationships(archive, path):
    """Ucita veze iz DOCX XML datoteke."""
    if path not in archive.namelist():
        return {}

    root = ET.fromstring(archive.read(path))
    relationships = {}

    for item in root.findall("rel:Relationship", NS):
        relationships[item.attrib.get("Id")] = {
            "target": item.attrib.get("Target"),
            "type": item.attrib.get("Type"),
            "mode": item.attrib.get("TargetMode"),
        }

    return relationships


def resolve_part(base_part, target):
    """Odreduje putanju povezane DOCX datoteke."""
    if not target or target.startswith("file:"):
        return None

    if target.startswith("/"):
        return normpath(unquote(target.lstrip("/")))

    return normpath(
        join(dirname(base_part), unquote(target))
    )


def extract_chart_title(archive, chart_path):
    """Izdvaja i normalizira naslov grafikona."""
    root = ET.fromstring(archive.read(chart_path))

    title_parts = []

    for node in root.findall(".//c:title//a:t", NS):
        if node.text:
            title_parts.append(node.text)

    return normalize_text(" ".join(title_parts))


def extract_cache_points(cache):
    """Izdvaja indeksirane vrijednosti iz XML predmemorije."""
    if cache is None:
        return []

    points = []

    for point in cache.findall("c:pt", NS):
        index = point.attrib.get("idx")
        value_node = point.find("c:v", NS)

        if value_node is None:
            continue

        points.append({
            "index": int(index) if index and index.isdigit() else index,
            "value": normalize_text(value_node.text),
        })

    return points


def extract_reference_values(node):
    """Izdvaja tekst ili predmemorirane vrijednosti serije."""
    if node is None:
        return {
            "formula": None,
            "values": [],
        }

    formula_node = node.find(".//c:f", NS)
    cache = node.find(".//c:strCache", NS)

    if cache is None:
        cache = node.find(".//c:numCache", NS)

    return {
        "formula": (
            normalize_text(formula_node.text)
            if formula_node is not None
            else None
        ),
        "values": extract_cache_points(cache),
    }


def extract_series_data(chart_root):
    """Izdvaja nazive, kategorije i vrijednosti serija."""
    series_data = []

    series_nodes = chart_root.findall(".//c:ser", NS)

    for index, series in enumerate(series_nodes, start=1):
        title_node = series.find("c:tx", NS)

        title = extract_reference_values(title_node)

        category_node = series.find("c:cat", NS)
        value_node = series.find("c:val", NS)

        categories = extract_reference_values(category_node)
        values = extract_reference_values(value_node)

        series_data.append({
            "series_index": index,
            "title": title,
            "categories": categories,
            "values": values,
            "review_required": True,
        })

    return series_data


def extract_chart_data(archive, chart_path):
    """Izdvaja podatke iz grafickih serija."""
    root = ET.fromstring(archive.read(chart_path))

    return {
        "series": extract_series_data(root),
        "review_required": True,
    }


def is_caption(text):
    """Provjerava pocinje li tekst oznakom figure."""
    return bool(
        re.match(
            r"^(figure|fig\.?|graph|grafikon|slika)\s*\d+",
            normalize_text(text),
            re.IGNORECASE,
        )
    )


def extract_document_order(archive):
    """Pronalazi redoslijed natpisa i grafikona."""
    root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find("w:body", NS)

    items = []
    current_caption = None
    current_caption_order = None

    for index, element in enumerate(list(body)):
        text = normalize_text(
            "".join(
                node.text or ""
                for node in element.findall(".//w:t", NS)
            )
        )

        if is_caption(text):
            current_caption = text
            current_caption_order = index

        chart_ids = [
            node.attrib.get(REL_ID)
            for node in element.findall(".//c:chart", NS)
            if node.attrib.get(REL_ID)
        ]

        for relationship_id in chart_ids:
            items.append({
                "document_order": index,
                "caption_order": current_caption_order,
                "relationship_id": relationship_id,
                "caption": current_caption,
            })

    return items


def extract_embedded_files(
    archive,
    chart_path,
    output_dir,
):
    """Izdvaja datoteke povezane s grafikonom."""
    relationship_path = (
        str(Path(chart_path).parent)
        + "/_rels/"
        + Path(chart_path).name
        + ".rels"
    )

    relationships = read_relationships(
        archive,
        relationship_path,
    )

    embedded_files = []

    for relationship in relationships.values():
        if relationship.get("mode") == "External":
            continue

        target = resolve_part(
            chart_path,
            relationship.get("target"),
        )

        if not target or target not in archive.namelist():
            continue

        if not target.startswith("word/embeddings/"):
            continue

        embedded_name = Path(target).name
        destination = output_dir / "embeddings" / embedded_name

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination.write_bytes(archive.read(target))

        relative_path = str(
            destination.relative_to(output_dir)
        )

        if relative_path not in embedded_files:
            embedded_files.append(relative_path)

    return embedded_files


def extract_chart_assets(archive, output_dir):
    """Izdvaja grafikone, njihove podatke i natpise."""
    relationships = read_relationships(
        archive,
        "word/_rels/document.xml.rels",
    )

    chart_order = extract_document_order(archive)

    chart_paths = sorted(
        (
            name
            for name in archive.namelist()
            if re.fullmatch(
                r"word/charts/chart\d+\.xml",
                name,
            )
        ),
        key=lambda value: int(
            re.search(r"chart(\d+)", value).group(1)
        ),
    )

    chart_by_relationship = {}

    for relationship_id, relationship in relationships.items():
        relationship_type = relationship.get("type", "")

        if not relationship_type.endswith("/chart"):
            continue

        chart_path = resolve_part(
            "word/document.xml",
            relationship.get("target"),
        )

        if chart_path:
            chart_by_relationship[relationship_id] = chart_path

    order_by_relationship = {
        item["relationship_id"]: item
        for item in chart_order
    }

    assets = []

    for index, chart_path in enumerate(chart_paths, start=1):
        relationship_id = next(
            (
                key
                for key, value in chart_by_relationship.items()
                if value == chart_path
            ),
            None,
        )

        order_item = order_by_relationship.get(
            relationship_id,
            {},
        )

        chart_root = ET.fromstring(archive.read(chart_path))

        chart_title = extract_chart_title(
            archive,
            chart_path,
        )

        chart_data = extract_chart_data(
            archive,
            chart_path,
        )

        filename = f"chart_{index}.xml"
        destination = output_dir / "charts" / filename

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination.write_bytes(
            archive.read(chart_path)
        )

        embedded_files = extract_embedded_files(
            archive,
            chart_path,
            output_dir,
        )

        assets.append({
            "id": f"chart_{index}",
            "kind": "word_chart",
            "source_part": chart_path,
            "relationship_id": relationship_id,
            "document_order": order_item.get("document_order"),
            "caption_order": order_item.get("caption_order"),
            "caption": order_item.get("caption"),
            "caption_key": normalize_caption(
                order_item.get("caption")
            ),
            "chart_title": chart_title,
            "chart_xml": str(
                destination.relative_to(output_dir)
            ),
            "embedded_files": embedded_files,
            "data": chart_data,
            "review_required": True,
            "rendered": False,
        })

    return assets


def group_chart_figures(charts):
    """Grupira grafikone koji dijele isti natpis i poziciju."""
    figures = []
    groups = {}

    for chart in charts:
        caption = chart.get("caption")
        caption_key = chart.get("caption_key")
        caption_order = chart.get("caption_order")

        if not caption:
            group_key = f"unassigned:{chart['id']}"
        else:
            group_key = (
                f"{caption_key}|{caption_order}"
            )

        if group_key not in groups:
            figure = {
                "id": f"figure_{len(figures) + 1}",
                "caption": caption,
                "caption_order": caption_order,
                "document_order": chart.get("document_order"),
                "charts": [],
                "review_required": True,
            }

            groups[group_key] = figure
            figures.append(figure)

        groups[group_key]["charts"].append(chart["id"])

    return figures


def extract_image_assets(archive, output_dir):
    """Izdvaja slikovne datoteke iz DOCX paketa."""
    assets = []

    for name in archive.namelist():
        if not name.startswith("word/media/"):
            continue

        destination = output_dir / "media" / Path(name).name

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination.write_bytes(archive.read(name))

        assets.append({
            "kind": "image",
            "source_part": name,
            "file": str(
                destination.relative_to(output_dir)
            ),
            "review_required": True,
        })

    return assets


def extract_visual_assets(docx_path, output_dir=None):
    """Izdvaja graficke resurse i sprema njihov inventar."""
    docx_path = Path(docx_path)

    if not docx_path.exists():
        raise FileNotFoundError(
            f"DOCX file not found: {docx_path}"
        )

    if output_dir is None:
        output_dir = docx_path.with_name(
            docx_path.stem + "_assets"
        )
    else:
        output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    with zipfile.ZipFile(docx_path, "r") as archive:
        charts = extract_chart_assets(
            archive,
            output_dir,
        )

        images = extract_image_assets(
            archive,
            output_dir,
        )

    figures = group_chart_figures(charts)

    manifest = {
        "extractor_version": PARSER_VERSION,
        "source_file": docx_path.name,
        "charts": charts,
        "figures": figures,
        "images": images,
        "summary": {
            "charts": len(charts),
            "figures": len(figures),
            "images": len(images),
            "rendered_charts": 0,
        },
    }

    manifest_path = output_dir / "visual_assets.json"

    with manifest_path.open("w", encoding="utf-8") as file:
        json.dump(
            manifest,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print("Visual asset extraction completed.")
    print(f"Charts: {len(charts)}")
    print(f"Figures: {len(figures)}")
    print(f"Images: {len(images)}")
    print(f"Manifest: {manifest_path}")

    return manifest


def main():
    """Pokrece izdvajanje grafickih resursa."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Extract visual assets from DOCX."
    )

    parser.add_argument(
        "input",
        help="Source DOCX file.",
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Output directory.",
    )

    args = parser.parse_args()

    extract_visual_assets(
        args.input,
        args.output,
    )


if __name__ == "__main__":
    main()

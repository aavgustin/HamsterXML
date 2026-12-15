"""
Pandoc JSON document parser.
Ovaj modul klasificira blokove i čuva izvorni sadržaj radi kasnije provjere.
"""
import argparse
import json
import re
from pathlib import Path


def inline_text(value):
    """Rekurzivno izvlači tekst iz Pandoc inline čvorova."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(inline_text(x) for x in value)
    if not isinstance(value, dict):
        return ""
    tag, content = value.get("t"), value.get("c")
    if tag in {"Space", "SoftBreak", "LineBreak"}:
        return " "
    if tag in {"Str", "Code"} and isinstance(content, str):
        return content
    if tag in {"Link", "Image"} and isinstance(content, list):
        return inline_text(content[1]) if len(content) > 1 else ""
    if tag == "Header" and isinstance(content, list):
        return inline_text(content[2]) if len(content) > 2 else ""
    return inline_text(content)


def block_text(block):
    """Vraća tekst bloka; izvorni Pandoc čvor ostaje neizmijenjen."""
    if not isinstance(block, dict):
        return inline_text(block)
    tag, content = block.get("t"), block.get("c")
    if tag == "Header":
        return inline_text(content[2]).strip() if isinstance(content, list) and len(content) > 2 else ""
    if tag in {"Para", "Plain", "CodeBlock"}:
        return inline_text(content).strip()
    if tag in {"BulletList", "OrderedList"}:
        items = content[-1] if tag == "OrderedList" and isinstance(content, list) else content
        return "\n".join(block_text(x) for x in (items or []))
    if tag == "BlockQuote":
        return "\n".join(block_text(x) for x in (content or [])) if isinstance(content, list) else block_text(content)
    return inline_text(content).strip()


def formatting_marks(value):
    """Bilježi oznake formatiranja u inline sadržaju."""
    marks = []
    def visit(node):
        if isinstance(node, dict):
            tag = node.get("t")
            if tag in {"Strong", "Emph", "Underline", "Strikeout", "SmallCaps", "Superscript", "Subscript"} and tag not in marks:
                marks.append(tag)
            visit(node.get("c"))
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    return marks


def walk_blocks(blocks, path="blocks"):
    """Prolazi kroz blokove, popise, citate i sadržaj tablica."""
    for index, block in enumerate(blocks or []):
        current = f"{path}[{index}]"
        if not isinstance(block, dict):
            continue
        yield current, block
        tag, content = block.get("t"), block.get("c")
        if tag in {"BlockQuote", "Div"}:
            nested = content[-1] if tag == "Div" and isinstance(content, list) else content
            if isinstance(nested, list):
                yield from walk_blocks(nested, current + ".c")
        elif tag in {"BulletList", "OrderedList"}:
            items = content[-1] if tag == "OrderedList" and isinstance(content, list) else content
            for i, item in enumerate(items or []):
                if isinstance(item, list):
                    yield from walk_blocks(item, f"{current}.items[{i}]")
        elif tag == "Table":
            yield from walk_table(content, current + ".c")


def walk_table(value, path):
    """Pretražuje rekurzivno sve blokove unutar ćelija tablice."""
    if isinstance(value, dict):
        if value.get("t") in {"Para", "Plain", "Header", "BlockQuote", "BulletList", "OrderedList", "Table", "CodeBlock", "Div"}:
            yield path, value
            content = value.get("c")
            if value.get("t") == "Table":
                yield from walk_table(content, path + ".c")
            elif value.get("t") in {"BlockQuote", "Div", "BulletList", "OrderedList"}:
                yield from walk_table(content, path + ".c")
        else:
            for key, child in value.items():
                yield from walk_table(child, f"{path}.{key}")
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk_table(child, f"{path}[{i}]")


def classify(document):
    """Dodjeljuje početne klasifikacije bez odbacivanja neprepoznatih blokova."""
    source_blocks = document["blocks"]
    records = []
    top_records = []
    for path, block in walk_blocks(source_blocks):
        record = {
            "path": path,
            "pandoc_type": block.get("t"),
            "text": block_text(block),
            "formatting": formatting_marks(block),
            "classification": "unclassified",
            "confidence": "low",
            "source": block
        }
        records.append(record)
        if path.startswith("blocks[") and "." not in path:
            top_records.append(record)

    candidates = [r for r in top_records if r["text"]]
    if candidates and candidates[0]["pandoc_type"] in {"Para", "Plain", "Header"} and len(candidates[0]["text"]) > 15:
        candidates[0]["classification"] = "article_title_candidate"
        candidates[0]["confidence"] = "medium"

    abstract_mode = False
    references_mode = False
    keyword_pattern = re.compile(r"^(key\s*words?|keywords|ključne\s*riječi)\s*[:.]?\s*", re.I)
    date_pattern = re.compile(r"^(received|accepted|published|submitted)\s*:", re.I)
    heading_pattern = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s+\S")

    for r in top_records:
        text = r["text"].strip()
        normalized = re.sub(r"\s+", " ", text).strip().rstrip(":").lower()
        if not text:
            continue
        if normalized in {"abstract", "sažetak"}:
            r["classification"], r["confidence"] = "abstract_heading", "high"
            abstract_mode, references_mode = True, False
        elif normalized in {"references", "bibliography", "literatura", "reference"}:
            r["classification"], r["confidence"] = "references_heading", "high"
            references_mode, abstract_mode = True, False
        elif keyword_pattern.match(text):
            r["classification"], r["confidence"] = "keywords", "high"
            abstract_mode = False
        elif date_pattern.match(text):
            r["classification"], r["confidence"] = "editorial_date", "medium"
        elif abstract_mode:
            r["classification"], r["confidence"] = "abstract_text", "medium"
        elif references_mode:
            r["classification"], r["confidence"] = "reference_candidate", "medium"
        elif r["pandoc_type"] == "Header":
            r["classification"], r["confidence"] = "section_heading", "high"
        elif r["pandoc_type"] == "Table":
            r["classification"], r["confidence"] = "table", "high"
        elif r["pandoc_type"] == "Image":
            r["classification"], r["confidence"] = "figure", "high"
        elif r["pandoc_type"] in {"BulletList", "OrderedList"}:
            r["classification"], r["confidence"] = "list", "high"
        elif r["pandoc_type"] == "Para" and "Strong" in r["formatting"] and (
            heading_pattern.match(text) or (text.upper() == text and len(text) < 120 and len(text.split()) <= 12)
        ):
            r["classification"], r["confidence"] = "section_heading_candidate", "medium"

    # Autori i afilijacije ostaju kandidati jer raspored u Wordu nije uvijek jednoznačan.
    if candidates:
        title_position = top_records.index(candidates[0])
        for r in top_records[title_position + 1:title_position + 13]:
            if r["classification"] != "unclassified" or not r["text"]:
                continue
            if re.search(r"\b(University|Faculty|Institute|Department|College)\b", r["text"], re.I):
                r["classification"], r["confidence"] = "affiliation_candidate", "medium"
            elif len(r["text"].split()) <= 7 and not re.search(r"[.!?;]", r["text"]):
                r["classification"], r["confidence"] = "author_candidate", "low"

    counts = {}
    for r in records:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    return {
        "parser_version": "0.1.0",
        "pandoc_api_version": document.get("pandoc-api-version"),
        "summary": {
            "top_level_blocks": len(source_blocks),
            "all_discovered_blocks": len(records),
            "classifications": counts
        },
        "blocks": records
    }


def main():
    parser = argparse.ArgumentParser(description="Classify blocks in a Pandoc JSON document.")
    parser.add_argument("input", help="Path to the Pandoc JSON file.")
    parser.add_argument("-o", "--output", help="Path to the output analysis JSON.")
    args = parser.parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else input_path.with_name(input_path.stem + "_parsed.json")
    try:
        with input_path.open("r", encoding="utf-8") as file:
            document = json.load(file)
        if not isinstance(document, dict) or not isinstance(document.get("blocks"), list):
            raise ValueError("Input is not a valid Pandoc JSON document.")
        result = classify(document)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, indent=2)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        raise SystemExit(f"Parsing failed: {error}") from error

    print(f"Parsing completed. Discovered blocks: {result['summary']['all_discovered_blocks']}")
    print(f"Analysis saved to: {output_path}")
    print("Classification summary:")
    for name, count in sorted(result["summary"]["classifications"].items()):
        print(f"  {name}: {count}")


if __name__ == "__main__":
    main()


"""
Pandoc JSON document parser.
Izdvaja blokove, tekst, formatiranje i izvorni sadrzaj.
"""

import argparse
import json
import subprocess
from pathlib import Path


PARSER_VERSION = "0.3.0"

BLOCK_TYPES = {
    "Plain",
    "Para",
    "LineBlock",
    "CodeBlock",
    "RawBlock",
    "BlockQuote",
    "OrderedList",
    "BulletList",
    "DefinitionList",
    "Header",
    "HorizontalRule",
    "Table",
    "Div",
    "Figure",
}

FORMATTING_TYPES = {
    "Strong",
    "Emph",
    "Underline",
    "Strikeout",
    "SmallCaps",
    "Superscript",
    "Subscript",
}


def extract_inline_text(value):
    """Izvlaci citljiv tekst iz Pandoc inline elemenata."""

    if isinstance(value, str):
        return value

    if isinstance(value, list):
        return "".join(extract_inline_text(item) for item in value)

    if not isinstance(value, dict):
        return ""

    node_type = value.get("t")
    content = value.get("c")

    if node_type in {"Space", "SoftBreak", "LineBreak"}:
        return " "

    if node_type in {"Str", "RawInline"}:
        return content if node_type == "Str" and isinstance(content, str) else ""

    if node_type in {"Code", "Math"}:
        if isinstance(content, list) and len(content) > 1:
            return str(content[1])
        return ""

    if node_type in {"Link", "Image"}:
        if isinstance(content, list) and len(content) > 1:
            return extract_inline_text(content[1])
        return ""

    if node_type == "Note":
        return extract_inline_text(content)

    return extract_inline_text(content)


def extract_block_text(block):
    """Izvlaci tekst iz pojedinog Pandoc bloka."""

    if not isinstance(block, dict):
        return ""

    block_type = block.get("t")
    content = block.get("c")

    if block_type == "CodeBlock":
        if isinstance(content, list) and len(content) > 1:
            return str(content[1]).strip()
        return ""

    if block_type == "LineBlock":
        return "\n".join(
            extract_inline_text(line).strip()
            for line in content or []
        )

    if block_type in {"BulletList", "OrderedList"}:
        items = content

        if block_type == "OrderedList" and isinstance(content, list):
            items = content[-1] if content else []

        return "\n".join(
            "\n".join(
                extract_block_text(item)
                for item in list_item
            )
            for list_item in items or []
            if isinstance(list_item, list)
        )

    if block_type == "BlockQuote":
        return "\n".join(
            extract_block_text(item)
            for item in content or []
        )

    if block_type == "Header":
        if isinstance(content, list) and len(content) > 2:
            return extract_inline_text(content[2]).strip()
        return ""

    return extract_inline_text(content).strip()


def extract_formatting(value):
    """Pronalazi oznake formatiranja u Pandoc cvoru."""

    formats = set()

    def visit(node):
        if isinstance(node, dict):
            node_type = node.get("t")

            if node_type in FORMATTING_TYPES:
                formats.add(node_type)

            visit(node.get("c"))

        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(value)

    return sorted(formats)


def create_block_record(path, block, is_top_level):
    """Stvara zapis o izdvojenom bloku."""

    return {
        "path": path,
        "source_index": (
            int(path.split("[")[-1].split("]")[0])
            if is_top_level
            else None
        ),
        "is_top_level": is_top_level,
        "pandoc_type": block.get("t"),
        "text": extract_block_text(block),
        "formatting": extract_formatting(block),
        "classification": "unclassified",
        "confidence": "low",
        "source": block,
    }


def walk_nested_blocks(value, path):
    """Rekurzivno pronalazi ugnijezdene Pandoc blokove."""

    if isinstance(value, dict):
        node_type = value.get("t")

        if node_type in BLOCK_TYPES:
            yield path, value

            yield from walk_nested_blocks(
                value.get("c"),
                path + ".c",
            )
            return

        for key, child in value.items():
            if key == "t":
                continue

            yield from walk_nested_blocks(
                child,
                f"{path}.{key}",
            )

    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_nested_blocks(
                child,
                f"{path}[{index}]",
            )


def extract_blocks(document):
    """Izdvaja glavne i ugnijezdene blokove dokumenta."""

    source_blocks = document.get("blocks", [])

    if not isinstance(source_blocks, list):
        raise ValueError("Pandoc document blocks must be a list.")

    records = []

    for index, block in enumerate(source_blocks):
        if not isinstance(block, dict):
            continue

        path = f"blocks[{index}]"

        records.append(
            create_block_record(path, block, True)
        )

        yield_nested = walk_nested_blocks(
            block.get("c"),
            path + ".c",
        )

        for nested_path, nested_block in yield_nested:
            records.append(
                create_block_record(
                    nested_path,
                    nested_block,
                    False,
                )
            )

    return records


def parse_document(input_path, output_path=None):
    """Pretvara DOCX u strukturirani Pandoc JSON."""

    input_path = Path(input_path)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Input document not found: {input_path}"
        )

    if input_path.suffix.lower() != ".docx":
        raise ValueError("Only DOCX documents are supported.")

    command = [
        "pandoc",
        str(input_path),
        "--from=docx",
        "--to=json",
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError(
            "Pandoc executable was not found."
        ) from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"Pandoc conversion failed: {error.stderr}"
        ) from error

    try:
        document = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ValueError(
            "Pandoc returned invalid JSON."
        ) from error

    if not isinstance(document, dict):
        raise ValueError("Invalid Pandoc document structure.")

    blocks = extract_blocks(document)

    top_level_count = sum(
        block["is_top_level"]
        for block in blocks
    )

    parsed = {
        "parser_version": PARSER_VERSION,
        "source_file": input_path.name,
        "pandoc_api_version": document.get(
            "pandoc-api-version"
        ),
        "summary": {
            "top_level_blocks": top_level_count,
            "all_discovered_blocks": len(blocks),
            "nested_blocks": len(blocks) - top_level_count,
        },
        "blocks": blocks,
    }

    if output_path:
        destination = Path(output_path)
    else:
        destination = input_path.with_name(
            input_path.stem + "_parsed.json"
        )

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with destination.open("w", encoding="utf-8") as file:
        json.dump(
            parsed,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print("Document parsing completed successfully.")
    print(f"Top-level blocks: {top_level_count}")
    print(f"Nested blocks: {len(blocks) - top_level_count}")
    print(f"Total blocks: {len(blocks)}")
    print(f"Output saved to: {destination}")

    return parsed


def main():
    parser = argparse.ArgumentParser(
        description="Parse a DOCX document using Pandoc."
    )

    parser.add_argument(
        "input",
        help="Path to the DOCX document.",
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Output path for parsed JSON.",
    )

    args = parser.parse_args()

    try:
        parse_document(args.input, args.output)
    except (OSError, ValueError, RuntimeError) as error:
        raise SystemExit(
            f"Document parsing failed: {error}"
        ) from error


if __name__ == "__main__":
    main()

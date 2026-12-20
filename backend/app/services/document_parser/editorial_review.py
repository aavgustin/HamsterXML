
"""
Editorial review data and editing operations.
Cuva izvorni tekst i korisnicke izmjene odvojeno.
"""

import json
from pathlib import Path


REVIEW_VERSION = "0.2.0"

VALID_REVIEW_STATUSES = {"pending", "reviewed"}


def create_review_data(classified):
    # priprema odlomke za urednicko sucelje
    review_blocks = []
    seen_ids = set()

    for block in classified.get("blocks", []):
        if not block.get("is_top_level"):
            continue

        block_id = block.get("id")

        if not block_id:
            raise ValueError(
                f"Missing block ID for source path: {block.get('path')}"
            )

        if block_id in seen_ids:
            raise ValueError(f"Duplicate block ID: {block_id}")

        seen_ids.add(block_id)

        original_text = block.get("text", "")
        category = block.get("classification", "other")

        review_blocks.append({
            "id": block_id,
            "source_path": block["path"],
            "pandoc_type": block.get("pandoc_type"),
            "original_text": original_text,
            "edited_text": original_text,
            "word_style": block.get("word_style"),
            "original_category": category,
            "category": category,
            "confidence": block.get("confidence", "low"),
            "is_modified": False,
            "is_deleted": False,
            "review_status": "pending",
            "source": block.get("source"),
        })

    return {
        "review_version": REVIEW_VERSION,
        "source_parser_version": classified.get("parser_version"),
        "source_classifier_version": classified.get("classifier_version"),
        "summary": {
            "total_blocks": len(review_blocks),
            "pending_blocks": len(review_blocks),
            "reviewed_blocks": 0,
            "modified_blocks": 0,
            "deleted_blocks": 0,
        },
        "blocks": review_blocks,
    }


def update_block(review_data, block_id, changes):
    # primjenjuje dopustene izmjene jednog odlomka
    allowed_fields = {
        "edited_text",
        "category",
        "is_deleted",
        "review_status",
    }

    unknown_fields = set(changes) - allowed_fields

    if unknown_fields:
        raise ValueError(
            f"Unsupported fields: {', '.join(sorted(unknown_fields))}"
        )

    block = next(
        (
            item for item in review_data["blocks"]
            if item["id"] == block_id
        ),
        None,
    )

    if block is None:
        raise ValueError("Block not found.")

    if "edited_text" in changes:
        if not isinstance(changes["edited_text"], str):
            raise ValueError("Edited text must be a string.")

        block["edited_text"] = changes["edited_text"]

    if "category" in changes:
        if (
            not isinstance(changes["category"], str)
            or not changes["category"].strip()
        ):
            raise ValueError("Category must be a non-empty string.")

        block["category"] = changes["category"].strip()

    if "is_deleted" in changes:
        if not isinstance(changes["is_deleted"], bool):
            raise ValueError("Deletion flag must be a boolean.")

        block["is_deleted"] = changes["is_deleted"]

    if "review_status" in changes:
        if changes["review_status"] not in VALID_REVIEW_STATUSES:
            raise ValueError("Invalid review status.")

        block["review_status"] = changes["review_status"]

    block["is_modified"] = (
        block["edited_text"] != block["original_text"]
        or block["category"] != block["original_category"]
        or block["is_deleted"]
    )

    update_summary(review_data)

    return block


def update_summary(review_data):
    # osvjezava statistiku urednickog pregleda
    blocks = review_data.get("blocks", [])

    review_data["summary"] = {
        "total_blocks": len(blocks),
        "pending_blocks": sum(
            block["review_status"] == "pending"
            for block in blocks
        ),
        "reviewed_blocks": sum(
            block["review_status"] == "reviewed"
            for block in blocks
        ),
        "modified_blocks": sum(
            block["is_modified"]
            for block in blocks
        ),
        "deleted_blocks": sum(
            block["is_deleted"]
            for block in blocks
        ),
    }


def save_review(review_data, output_path):
    # sprema izmjene osobe koja ureduje u json
    update_summary(review_data)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(review_data, file, ensure_ascii=False, indent=2)


def load_review(input_path):
    # ucitava prethodno spremljene urednicke izmjene
    with Path(input_path).open("r", encoding="utf-8") as file:
        review_data = json.load(file)

    update_summary(review_data)

    return review_data


def main():
    # izradjuje pocetni urednicki json iz klasifikacije
    import argparse

    parser = argparse.ArgumentParser(
        description="Prepare editorial review data."
    )
    parser.add_argument("input", help="Path to classified JSON.")
    parser.add_argument("-o", "--output", help="Output review JSON.")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else (
        input_path.with_name(
            input_path.stem.replace("_classified", "") + "_review.json"
        )
    )

    with input_path.open("r", encoding="utf-8") as file:
        classified = json.load(file)

    review_data = create_review_data(classified)
    save_review(review_data, output_path)

    print("Editorial review data created successfully.")
    print(f"Output saved to: {output_path}")
    print(f"Blocks ready for review: {review_data['summary']['total_blocks']}")


if __name__ == "__main__":
    main()

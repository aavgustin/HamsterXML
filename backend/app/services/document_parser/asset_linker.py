
"""
Povezivanje izdvojenih grafikona s modelom clanka.
"""

import argparse
import json
import os
import re
from pathlib import Path


LINKER_VERSION = "0.1.1"


def normalize_caption(value):
    """Normalizira opis figure za usporedbu."""
    text = re.sub(r"\s+", " ", value or "").strip()
    return text.casefold().rstrip(" .:;")


def load_json(path):
    """Ucita JSON datoteku."""
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    """Sprema povezani model clanka."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
        )


def build_figure_map(manifest, manifest_path, model_path):
    """Izraduje mapu figura i njihovih PNG datoteka."""
    manifest_dir = manifest_path.parent
    model_dir = model_path.parent

    figure_map = {}

    for figure in manifest.get("figures", []):
        caption = normalize_caption(
            figure.get("caption")
        )

        if not caption:
            continue

        graphics = []

        for graphic in figure.get("graphics", []):
            relative_file = graphic.get("file")

            if not relative_file:
                continue

            image_path = (
                manifest_dir / Path(relative_file)
            ).resolve()

            if not image_path.is_file():
                continue

            href = Path(
                os.path.relpath(
                    image_path,
                    model_dir.resolve(),
                )
            ).as_posix()

            graphics.append({
                "chart_id": graphic.get("chart_id"),
                "href": href,
                "source_file": str(image_path),
                "review_required": True,
            })

        figure_map[caption] = {
            "id": figure.get("id"),
            "graphics": graphics,
            "rendered": bool(graphics),
            "review_required": True,
        }

    return figure_map


def apply_figure_link(
    item,
    linked,
    linked_ids,
    linked_graphics,
):
    """Primjenjuje poveznice i biljezi povezane resurse."""
    item["figure_id"] = linked["id"]
    item["graphics"] = linked["graphics"]
    item["rendered"] = linked["rendered"]
    item["review_required"] = True

    if linked["id"]:
        linked_ids.add(linked["id"])

    for graphic in linked["graphics"]:
        graphic_key = (
            linked["id"],
            graphic.get("chart_id"),
            graphic.get("href"),
        )
        linked_graphics.add(graphic_key)


def link_body_items(
    items,
    figure_map,
    linked_ids,
    linked_graphics,
):
    """Povezuje graficke datoteke s opisima u tekstu."""
    for item in items:
        if not isinstance(item, dict):
            continue

        if item.get("type") == "figure_caption":
            caption_key = normalize_caption(
                item.get("text")
            )

            linked = figure_map.get(caption_key)

            if linked:
                apply_figure_link(
                    item,
                    linked,
                    linked_ids,
                    linked_graphics,
                )

        if isinstance(item.get("content"), list):
            link_body_items(
                item["content"],
                figure_map,
                linked_ids,
                linked_graphics,
            )

        if isinstance(item.get("subsections"), list):
            link_body_items(
                item["subsections"],
                figure_map,
                linked_ids,
                linked_graphics,
            )


def link_visual_assets(model, manifest, manifest_path, model_path):
    """Povezuje figure iz manifesta s modelom clanka."""
    figure_map = build_figure_map(
        manifest,
        manifest_path,
        model_path,
    )

    linked_ids = set()
    linked_graphics = set()

    link_body_items(
        model.get("body", []),
        figure_map,
        linked_ids,
        linked_graphics,
    )

    for figure in model.get("figures", []):
        caption_key = normalize_caption(
            figure.get("text")
        )

        linked = figure_map.get(caption_key)

        if linked:
            apply_figure_link(
                figure,
                linked,
                linked_ids,
                linked_graphics,
            )

    manifest_figure_ids = {
        figure.get("id")
        for figure in manifest.get("figures", [])
        if figure.get("id")
    }

    model["visual_assets"] = {
        "linker_version": LINKER_VERSION,
        "manifest_source": str(manifest_path),
        "figures_in_manifest": len(
            manifest.get("figures", [])
        ),
        "figures_linked": len(linked_ids),
        "graphics_linked": len(linked_graphics),
        "unlinked_figures": [
            figure.get("id")
            for figure in manifest.get("figures", [])
            if figure.get("id") not in linked_ids
        ],
    }

    return model


def main():
    """Pokrece povezivanje grafikona."""
    parser = argparse.ArgumentParser(
        description="Link rendered charts to article model."
    )

    parser.add_argument(
        "article",
        type=Path,
        help="Path to article model JSON.",
    )

    parser.add_argument(
        "manifest",
        type=Path,
        help="Path to visual_assets.json.",
    )

    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output article JSON path.",
    )

    args = parser.parse_args()

    model = load_json(args.article)
    manifest = load_json(args.manifest)

    linked_model = link_visual_assets(
        model,
        manifest,
        args.manifest.resolve(),
        args.article.resolve(),
    )

    output_path = (
        args.output
        if args.output
        else args.article.with_name(
            f"{args.article.stem}_visual.json"
        )
    )

    save_json(
        output_path,
        linked_model,
    )

    summary = linked_model["visual_assets"]

    print("Visual asset linking completed.")
    print(
        f"Figures linked: {summary['figures_linked']}"
    )
    print(
        f"Graphics linked: {summary['graphics_linked']}"
    )
    print(
        f"Unlinked figures: {len(summary['unlinked_figures'])}"
    )
    print(f"Output saved to: {output_path}")


if __name__ == "__main__":
    main()

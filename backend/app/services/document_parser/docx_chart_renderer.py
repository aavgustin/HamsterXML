
"""
Renderiranje DOCX grafikona u PNG slike.
"""

import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


RENDERER_VERSION = "0.1.0"

NS = {
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}


def normalize_text(value):
    """Normalizira tekstualne oznake grafikona."""
    return re.sub(r"\s+", " ", value or "").strip()


def read_json(path):
    """Ucita JSON datoteku."""
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(path, data):
    """Sprema azurirani manifest."""
    with Path(path).open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
        )


def read_chart_type(chart_xml_path):
    """Prepoznaje vrstu grafikona iz izvornog XML-a."""
    root = ET.parse(chart_xml_path).getroot()

    chart_types = (
        ("barChart", "bar"),
        ("lineChart", "line"),
        ("pieChart", "pie"),
        ("doughnutChart", "doughnut"),
        ("scatterChart", "scatter"),
        ("areaChart", "area"),
        ("radarChart", "radar"),
    )

    for xml_name, chart_type in chart_types:
        node = root.find(f".//c:{xml_name}", NS)

        if node is not None:
            if chart_type == "bar":
                direction = node.find("c:barDir", NS)

                if direction is not None:
                    if direction.attrib.get("val") == "bar":
                        return "horizontal_bar"

                return "vertical_bar"

            return chart_type

    return "vertical_bar"


def get_series_title(series):
    """Dohvaca naziv serije iz predmemoriranih podataka."""
    values = (
        series.get("title", {})
        .get("values", [])
    )

    if values:
        return normalize_text(values[0].get("value"))

    return f"Series {series.get('series_index', '')}"


def get_categories(series):
    """Dohvaca oznake kategorija serije."""
    values = (
        series.get("categories", {})
        .get("values", [])
    )

    return [
        normalize_text(item.get("value"))
        for item in values
    ]


def get_numeric_values(series):
    """Pretvara vrijednosti serije u brojeve."""
    values = (
        series.get("values", {})
        .get("values", [])
    )

    result = []

    for item in values:
        raw_value = normalize_text(item.get("value"))

        try:
            result.append(float(raw_value))
        except (TypeError, ValueError):
            result.append(None)

    return result


def prepare_series(chart):
    """Priprema podatke serija za crtanje."""
    prepared = []

    for series in chart.get("data", {}).get("series", []):
        categories = get_categories(series)
        values = get_numeric_values(series)

        count = min(len(categories), len(values))

        if count == 0:
            continue

        prepared.append({
            "name": get_series_title(series),
            "categories": categories[:count],
            "values": values[:count],
        })

    return prepared


def get_common_categories(series_list):
    """Odabire zajednicke kategorije serija."""
    if not series_list:
        return []

    return series_list[0]["categories"]


def render_bar_chart(ax, series_list, chart_type):
    """Crta vodoravni ili okomiti stupcasti grafikon."""
    categories = get_common_categories(series_list)

    if not categories:
        return False

    series_count = len(series_list)
    category_count = len(categories)

    positions = list(range(category_count))
    bar_width = 0.8 / max(series_count, 1)

    for series_index, series in enumerate(series_list):
        offset = (
            series_index - (series_count - 1) / 2
        ) * bar_width

        values = [
            value if value is not None else 0
            for value in series["values"]
        ]

        if chart_type == "horizontal_bar":
            current_positions = [
                position + offset
                for position in positions
            ]

            ax.barh(
                current_positions,
                values,
                height=bar_width,
                label=series["name"],
            )
        else:
            current_positions = [
                position + offset
                for position in positions
            ]

            ax.bar(
                current_positions,
                values,
                width=bar_width,
                label=series["name"],
            )

    if chart_type == "horizontal_bar":
        ax.set_yticks(positions)
        ax.set_yticklabels(categories)
        ax.invert_yaxis()
        ax.set_xlabel("Value")
    else:
        ax.set_xticks(positions)
        ax.set_xticklabels(
            categories,
            rotation=35,
            ha="right",
        )
        ax.set_ylabel("Value")

    return True


def render_line_chart(ax, series_list):
    """Crta linijski grafikon."""
    categories = get_common_categories(series_list)

    if not categories:
        return False

    positions = list(range(len(categories)))

    for series in series_list:
        values = [
            value if value is not None else float("nan")
            for value in series["values"]
        ]

        ax.plot(
            positions[:len(values)],
            values,
            marker="o",
            label=series["name"],
        )

    ax.set_xticks(positions)
    ax.set_xticklabels(
        categories,
        rotation=35,
        ha="right",
    )
    ax.set_ylabel("Value")

    return True


def render_pie_chart(ax, series_list):
    """Crta kruzni grafikon za prvu seriju."""
    if not series_list:
        return False

    series = series_list[0]

    values = [
        value
        for value in series["values"]
        if value is not None and value >= 0
    ]

    categories = series["categories"][:len(values)]

    if not values or sum(values) <= 0:
        return False

    ax.pie(
        values,
        labels=categories,
        autopct="%1.1f%%",
    )

    return True


def render_scatter_chart(ax, series_list):
    """Crta rasprsen grafikon iz numerickih vrijednosti."""
    if not series_list:
        return False

    for series in series_list:
        values = [
            value
            for value in series["values"]
            if value is not None
        ]

        if not values:
            continue

        positions = list(range(len(values)))

        ax.scatter(
            positions,
            values,
            label=series["name"],
        )

    ax.set_xlabel("Index")
    ax.set_ylabel("Value")

    return True


def render_chart(chart, assets_dir, output_dir):
    """Renderira jedan grafikon u PNG datoteku."""
    chart_xml_path = (
        assets_dir / chart["chart_xml"]
    )

    if not chart_xml_path.exists():
        raise FileNotFoundError(
            f"Chart XML not found: {chart_xml_path}"
        )

    series_list = prepare_series(chart)

    if not series_list:
        return None

    chart_type = read_chart_type(chart_xml_path)

    if chart_type == "horizontal_bar":
        longest_label = max(
            len(category)
            for category in get_common_categories(series_list)
        )

        height = max(
            5,
            min(18, len(get_common_categories(series_list)) * 0.28),
        )

        width = max(
            10,
            min(18, 8 + longest_label * 0.04),
        )
    else:
        width = 12
        height = 7

    fig, ax = plt.subplots(
        figsize=(width, height),
    )

    chart_title = normalize_text(
        chart.get("chart_title")
    )

    if chart_title:
        ax.set_title(chart_title)

    if chart_type in {
        "horizontal_bar",
        "vertical_bar",
    }:
        success = render_bar_chart(
            ax,
            series_list,
            chart_type,
        )

    elif chart_type == "line":
        success = render_line_chart(
            ax,
            series_list,
        )

    elif chart_type in {"pie", "doughnut"}:
        success = render_pie_chart(
            ax,
            series_list,
        )

    elif chart_type == "scatter":
        success = render_scatter_chart(
            ax,
            series_list,
        )

    else:
        success = render_bar_chart(
            ax,
            series_list,
            "vertical_bar",
        )

    if not success:
        plt.close(fig)
        return None

    if chart_type not in {"pie", "doughnut"}:
        ax.grid(
            axis="y",
            alpha=0.25,
        )

    if len(series_list) > 1:
        ax.legend()

    fig.tight_layout()

    output_path = output_dir / f"{chart['id']}.png"

    fig.savefig(
        output_path,
        dpi=200,
        bbox_inches="tight",
    )

    plt.close(fig)

    return output_path


def render_all_charts(manifest_path, output_dir=None):
    """Renderira grafikone i azurira manifest."""
    manifest_path = Path(manifest_path)
    assets_dir = manifest_path.parent

    manifest = read_json(manifest_path)

    if output_dir is None:
        output_dir = assets_dir / "rendered"
    else:
        output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    rendered_count = 0
    rendered_by_id = {}

    for chart in manifest.get("charts", []):
        output_path = render_chart(
            chart,
            assets_dir,
            output_dir,
        )

        if output_path is None:
            chart["rendered"] = False
            chart["rendered_file"] = None
            continue

        relative_path = str(
            output_path.relative_to(assets_dir)
        )

        chart["rendered"] = True
        chart["rendered_file"] = relative_path

        rendered_by_id[chart["id"]] = relative_path
        rendered_count += 1

    for figure in manifest.get("figures", []):
        graphics = []

        for chart_id in figure.get("charts", []):
            rendered_file = rendered_by_id.get(chart_id)

            if rendered_file:
                graphics.append({
                    "chart_id": chart_id,
                    "file": rendered_file,
                })

        figure["graphics"] = graphics
        figure["rendered"] = (
            len(graphics) == len(figure.get("charts", []))
            and bool(graphics)
        )

    manifest["renderer_version"] = RENDERER_VERSION
    manifest["summary"]["rendered_charts"] = rendered_count
    manifest["summary"]["rendered_figures"] = sum(
        bool(figure.get("rendered"))
        for figure in manifest.get("figures", [])
    )

    save_json(
        manifest_path,
        manifest,
    )

    print("Chart rendering completed.")
    print(f"Rendered charts: {rendered_count}")
    print(
        "Rendered figures: "
        f"{manifest['summary']['rendered_figures']}"
    )
    print(f"Output directory: {output_dir}")
    print(f"Updated manifest: {manifest_path}")

    return manifest


def main():
    """Pokrece renderiranje grafikona."""
    parser = argparse.ArgumentParser(
        description="Render charts extracted from DOCX."
    )

    parser.add_argument(
        "manifest",
        help="Path to visual_assets.json.",
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Output directory for PNG files.",
    )

    args = parser.parse_args()

    render_all_charts(
        args.manifest,
        args.output,
    )


if __name__ == "__main__":
    main()

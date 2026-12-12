import json
import sys
from pathlib import Path

#dobiveni pandoc output grupira neke vrste formatiranja zajedno (npr header i obican tekst su oboje "para"
# Ali ih moze raspoznati jer header je npr Str(podebljan)) 

# Vrste Pandoc blokova koje želimo prepoznati tijekom analize dokumenta
BLOCK_TYPES = {
    "Para",
    "Plain",
    "Header",
    "BlockQuote",
    "CodeBlock",
    "BulletList",
    "OrderedList",
    "Table",
    "Div",
    "Figure",
    "HorizontalRule",
}

# Vrste Pandoc inline elemenata koje mogu sadržavati tekst ili formatiranje
INLINE_TYPES = {
    "Str",
    "Space",
    "SoftBreak",
    "LineBreak",
    "Strong",
    "Emph",
    "Underline",
    "Strikeout",
    "Superscript",
    "Subscript",
    "SmallCaps",
    "Quoted",
    "Code",
    "Math",
    "RawInline",
    "Link",
    "Image",
    "Span",
}


def extract_inline_text(value):
    """
    Rekurzivno izdvaja čitljiv tekst iz Pandoc inline elemenata.
    Rekurzija omogućuje obradu elemenata koji se nalaze unutar drugih elemenata,
    primjerice teksta unutar podebljanog ili kurzivnog teksta.
    """

    if isinstance(value, str):
        return value

    if isinstance(value, list):
        return "".join(extract_inline_text(item) for item in value)

    if not isinstance(value, dict):
        return ""

    node_type = value.get("t")
    content = value.get("c")

    # Običan tekstualni element.
    if node_type == "Str":
        return content or ""

    # Razmaci i prijelomi redaka pretvaraju se u razmak.
    if node_type in {"Space", "SoftBreak", "LineBreak"}:
        return " "

    # Izdvajanje sadržaja iz programskog koda.
    if node_type == "Code":
        return content[1] if isinstance(content, list) else ""

    # Izdvajanje matematičkog izraza.
    if node_type == "Math":
        return content[1] if isinstance(content, list) else ""

    # Kod slike izdvajamo alternativni tekst, a ne samu putanju datoteke.
    if node_type == "Image":
        return extract_inline_text(content[1]) if isinstance(content, list) else ""

    # Sirovi HTML ili drugi formatirani sadržaj zasad ne obrađujemo.
    if node_type == "RawInline":
        return ""

    # Za ostale elemente nastavljamo rekurzivno tražiti tekst.
    return extract_inline_text(content)


def extract_formatting(value, formats=None):
    """
    Pronalazi vrste formatiranja koje se pojavljuju unutar elementa.
    Primjeri su podebljani tekst (Strong) i kurziv (Emph).
    """

    if formats is None:
        formats = set()

    if isinstance(value, list):
        for item in value:
            extract_formatting(item, formats)

    elif isinstance(value, dict):
        node_type = value.get("t")

        # Bilježimo samo elemente koji predstavljaju formatiranje teksta.
        if node_type in INLINE_TYPES:
            if node_type in {
                "Strong",
                "Emph",
                "Underline",
                "Strikeout",
                "Superscript",
                "Subscript",
            }:
                formats.add(node_type)

        # Nastavljamo pretraživati sadržaj elementa.
        extract_formatting(value.get("c"), formats)

    return sorted(formats)


def get_block_text(block):
    """
    Izdvaja tekst iz jednog Pandoc bloka.
    Posebno obrađuje programske blokove, a za ostale koristi
    funkciju za izdvajanje inline teksta.
    """

    block_type = block.get("t")
    content = block.get("c")

    # CodeBlock ima drukčiju strukturu sadržaja od običnog odlomka.
    if block_type == "CodeBlock":
        if isinstance(content, list) and len(content) > 1:
            return str(content[1])

    return extract_inline_text(content).strip()


def walk_blocks(value, path="blocks"):
    """
    Rekurzivno prolazi kroz Pandoc JSON strukturu i pronalazi blokove.
    Važno je da se obrađuju i blokovi unutar tablica, lista i citiranih dijelova.
    Putanja (path) bilježi gdje je pojedini blok pronađen u JSON strukturi.
    """

    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk_blocks(item, f"{path}[{index}]")
        return

    if not isinstance(value, dict):
        return

    node_type = value.get("t")

    # Ako je pronađen poznati blok, izdvajamo njegove podatke.
    if node_type in BLOCK_TYPES:
        text = get_block_text(value)
        formatting = extract_formatting(value.get("c"))

        yield {
            "type": node_type,
            "text": text,
            "formatting": formatting,
            "path": path,
        }

        # Ovi elementi mogu sadržavati druge blokove pa ih dodatno obrađujemo.
        if node_type in {
            "BlockQuote",
            "BulletList",
            "OrderedList",
            "Table",
            "Div",
            "Figure",
        }:
            yield from walk_blocks(value.get("c"), path + ".content")

        return

    # Ako trenutni element nije blok, pretražujemo njegove podređene elemente.
    for key, child in value.items():
        yield from walk_blocks(child, f"{path}.{key}")


def analyze(input_file):
    """
    Učitava Pandoc JSON, pokreće analizu i sprema rezultate u novu JSON datoteku.
    """

    input_path = Path(input_file)

    # Učitavanje Pandoc JSON datoteke.
    with input_path.open("r", encoding="utf-8") as file:
        document = json.load(file)

    # Pronalazak svih blokova unutar glavnog dijela dokumenta.
    blocks = list(walk_blocks(document.get("blocks", [])))

    # Priprema rezultata analize.
    output = {
        "source_file": input_path.name,
        "block_count": len(blocks),
        "blocks": [
            {
                "id": index,
                **block
            }
            for index, block in enumerate(blocks)
        ]
    }

    # Rezultat se sprema u datoteku s dodatkom "_analysis".
    output_path = input_path.with_name(
        input_path.stem + "_analysis.json"
    )

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(output, file, ensure_ascii=False, indent=2)

    # Ispis osnovnih informacija o uspješnosti analize.
    print(f"Number of detected blocks: {len(blocks)}")
    print(f"Analysis saved to: {output_path}")

    # Prikaz prvih 30 pronađenih blokova radi brze provjere rezultata.
    print("\nFIRST 30 BLOCKS")
    print("-" * 100)

    for index, block in enumerate(blocks[:30]):
        text = block["text"].replace("\n", " ")

        # Predugačak tekst skraćujemo samo u terminalskom prikazu.
        if len(text) > 160:
            text = text[:157] + "..."

        formatting = ", ".join(block["formatting"])

        print(
            f"{index:03} | "
            f"{block['type']:<14} | "
            f"{formatting:<20} | "
            f"{text}"
        )


# Ovaj dio pokreće analizu samo kada se datoteka izvršava izravno.
if __name__ == "__main__":

    # Provjera je li korisnik naveo putanju do ulazne JSON datoteke.
    if len(sys.argv) != 2:
        print(
            "Usage: python pandoc_analyzer.py "
            "input_file.json"
        )
        sys.exit(1)

    analyze(sys.argv[1])

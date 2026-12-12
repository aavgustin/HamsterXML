from app.services.document_parser.pandoc_parser import parse_docx
from collections import Counter
import json


DOCX_PATH = "../samples/test-article.docx"

result = parse_docx(DOCX_PATH)

print(json.dumps(result, indent=2, ensure_ascii=False))

# Brojimo koliko se puta pojavljuje svaki tip elementa.
element_counts = Counter(
    block["t"] for block in result["blocks"]
)

print("\n--- BROJ POJAVLJIVANJA ELEMENATA ---")

for element_type, count in element_counts.items():
    print(f"{element_type}: {count}")


# Ispisujemo detaljnu strukturu prvih 5 elemenata.
print("\n--- DETALJNA STRUKTURA PRVIH 5 ELEMENATA ---")

for index, block in enumerate(result["blocks"][:5]):
    print(f"\nElement {index}:")
    print(json.dumps(
        block,
        indent=2,
        ensure_ascii=False
    ))


# Ispisujemo detaljnu strukturu svih elemenata
# koji nisu obični odlomci.
print("\n--- STRUKTURA OSTALIH ELEMENATA ---")

for index, block in enumerate(result["blocks"]):
    if block["t"] != "Para":
        print(f"\nElement {index} ({block['t']}):")
        print(json.dumps(
            block,
            indent=2,
            ensure_ascii=False
        ))
# Kreiramo JSON datoteku s kompletnim Pandoc rezultatom.
with open(
    "../samples/pandoc-output.json",
    "w",
    encoding="utf-8"
) as file:
    json.dump(
        result,
        file,
        indent=2,
        ensure_ascii=False
    )

print("\nJSON datoteka uspješno spremljena!")
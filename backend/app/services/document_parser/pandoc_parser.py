
import json
import subprocess
from pathlib import Path

#klasa za grešku koja se pokaze tijekom pogreske u obradu datoteke
class PandocParserError(Exception):
    """processing erorr"""

#klasa koja obrađuje word dokument
#parametar koji prima je putanja do word dokumenta
def parse_docx(file_path: str) -> dict:
    """
    DOCX to Pandoc JSON AST
    """
    #pretvorba putanje u objekt, pa provjera ako datoteka uistinu postoji na toj putanji
    path = Path(file_path)
    if not path.exists():
        raise PandocParserError("DOCX file not found")

    #provjera ako je datoteka zapravo DOCX formata
    if path.suffix.lower() != ".docx":
        raise PandocParserError("Selected file is not in DOCX format")

    try:
        #suprocess je naredba kojom python pokrece vanjske programe (pandoc)
        result = subprocess.run(
            [
                "pandoc",
                str(path),
                "--from=docx",
                "--to=json"
            ],
            #izlaz ce se uhvatiti, biti kao tekst a ne byte, i ako pandoc javi gresku dobiti cemo iznimku
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True
        )
        #dobiveni JSON se pretvari u Python dictionary strukturu kako bi se podaci mogli obraditi
        document_data = json.loads(result.stdout)
        return document_data
    
    #greska ako python nemoze naci Pandoc
    except FileNotFoundError:
        raise PandocParserError(
            "Pandoc not installed or not in PATH"
        )

    #greska ako file nije obrađen
    except subprocess.CalledProcessError as error:
        raise PandocParserError(
            f"Pandoc failed to process the file {error.stderr}"
        )

    #greska ako izlaz koji je pandoc vratio nije u json formatu
    except json.JSONDecodeError:
        raise PandocParserError(
            "incorrect JSON returned"
        )

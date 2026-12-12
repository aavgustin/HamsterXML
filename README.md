# VeleriHrcakXML
VeleriHrcakXML/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   │
│   │   ├── core/
│   │   │
│   │   ├── schemas/
│   │   │
│   │   ├── services/
│   │   │   ├── document_parser/
│   │   │   ├── classifier/
│   │   │   ├── references/
│   │   │   └── jats/
│   │   │
│   │   └── main.py
│   │
│   ├── tests/
│   │
│   └── requirements.txt
│
├── frontend/
│
├── docs/
│
├── samples/
│
├── .gitignore
└── README.md

api/routes:         API endpointi i komunikacija s frontendom
core:	            Konfiguracija aplikacije i zajedničke postavke
schemas:	        Struktura podataka i modeli
document_parser:	Pandoc i obrada DOCX dokumenata
classifier:	        Prepoznavanje strukture članka
references:	        AnyStyle i obrada bibliografije
jats:	            Generiranje i validacija JATS XML-a
tests:	            Automatsko testiranje
docs:	            Tehnička dokumentacija
samples:	        Testni dokumenti i primjeri
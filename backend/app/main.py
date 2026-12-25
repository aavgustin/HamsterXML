
"""
FastAPI application for HamsterXML.
Prima DOCX dokumente i priprema strukturirani model clanka.
"""

import copy
import json
import tempfile

from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.services.document_parser.pandoc_parser import parse_document
from app.services.document_parser.classification import classify_blocks
from app.services.document_parser.article_builder import build_article
from app.services.document_parser.editorial_review import (
    create_review_data,
    save_review,
    load_review,
    update_block,
)


app = FastAPI(title="HamsterXML API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:9000",
        "http://127.0.0.1:9000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = PROJECT_ROOT / "samples"

PARSED_PATH = SAMPLES_DIR / "pandoc-output_parsed.json"
CLASSIFIED_PATH = SAMPLES_DIR / "pandoc-output_classified.json"
REVIEW_PATH = SAMPLES_DIR / "pandoc-output_review.json"
ARTICLE_PATH = SAMPLES_DIR / "pandoc-output_article.json"

MAX_FILE_SIZE = 20 * 1024 * 1024


class BlockUpdate(BaseModel):
    id: str
    edited_text: str
    category: str
    is_deleted: bool


class ReviewUpdate(BaseModel):
    blocks: list[BlockUpdate]


def rebuild_article_model():
    # ucitava klasificirani dokument i urednicke izmjene
    if not CLASSIFIED_PATH.exists():
        raise FileNotFoundError("Classified document not found.")

    if not REVIEW_PATH.exists():
        raise FileNotFoundError("Editorial review document not found.")

    with CLASSIFIED_PATH.open("r", encoding="utf-8") as file:
        classified = json.load(file)

    review_data = load_review(REVIEW_PATH)

    review_by_id = {
        block["id"]: block
        for block in review_data.get("blocks", [])
    }

    article_input = copy.deepcopy(classified)
    active_blocks = []

    for block in article_input.get("blocks", []):
        review_block = review_by_id.get(block.get("id"))

        if review_block:
            if review_block["is_deleted"]:
                continue

            block["text"] = review_block["edited_text"]
            block["classification"] = review_block["category"]

        active_blocks.append(block)

    article_input["blocks"] = active_blocks

    article = build_article(article_input)

    ARTICLE_PATH.parent.mkdir(parents=True, exist_ok=True)

    with ARTICLE_PATH.open("w", encoding="utf-8") as file:
        json.dump(
            article,
            file,
            ensure_ascii=False,
            indent=2,
        )

    return article


def process_document_file(input_path: Path):
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    parsed = parse_document(
        input_path,
        output_path=PARSED_PATH,
    )

    classified = classify_blocks(parsed)

    with CLASSIFIED_PATH.open("w", encoding="utf-8") as file:
        json.dump(
            classified,
            file,
            ensure_ascii=False,
            indent=2,
        )

    review_data = create_review_data(classified)
    save_review(review_data, REVIEW_PATH)

    article = rebuild_article_model()

    return {
        "filename": input_path.name,
        "summary": review_data["summary"],
        "article_statistics": article["statistics"],
        "blocks": [
            {
                "id": block["id"],
                "original_text": block["original_text"],
                "edited_text": block["edited_text"],
                "original_category": block["original_category"],
                "category": block["category"],
                "is_deleted": block["is_deleted"],
                "is_modified": block["is_modified"],
            }
            for block in review_data["blocks"]
        ],
    }


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/documents/process")
async def process_document(file: UploadFile = File(...)):
    filename = file.filename or ""

    if not filename.lower().endswith(".docx"):
        raise HTTPException(
            status_code=400,
            detail="Only DOCX documents are supported.",
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded document is empty.",
        )

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="The document exceeds the 20 MB limit.",
        )

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".docx",
            delete=False,
        ) as temporary_file:
            temporary_file.write(content)
            temporary_path = Path(temporary_file.name)

        result = await run_in_threadpool(
            process_document_file,
            temporary_path,
        )

        return result

    except (OSError, ValueError, RuntimeError) as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error

    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


@app.put("/api/documents/review")
def update_review(payload: ReviewUpdate):
    if not REVIEW_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="No document is currently loaded.",
        )

    try:
        review_data = load_review(REVIEW_PATH)

        for item in payload.blocks:
            update_block(
                review_data,
                item.id,
                {
                    "edited_text": item.edited_text,
                    "category": item.category,
                    "is_deleted": item.is_deleted,
                },
            )

        save_review(review_data, REVIEW_PATH)

        article = rebuild_article_model()

        return {
            "status": "saved",
            "summary": review_data["summary"],
            "article_statistics": article["statistics"],
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except (OSError, RuntimeError) as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error

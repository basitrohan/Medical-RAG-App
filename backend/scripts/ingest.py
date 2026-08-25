import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.ingestion.document_parser import _build_converter, save_as_markdown
from app.ingestion.chunker import chunk_document

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")

def run_ingestion():
    converter = _build_converter()
    pdf_files = sorted(RAW_DIR.glob("*.pdf"))

    for pdf_path in pdf_files:
        chunks_path = PROCESSED_DIR / (pdf_path.stem + "_chunk.json")
        if chunks_path.exists():
            continue
        print(f"Processing {pdf_path.name}...")
        try:
            doc = converter.convert(str(pdf_path)).document
            save_as_markdown(doc, str(pdf_path))

            chunks = chunk_document(doc)
            chunks_path = PROCESSED_DIR / (pdf_path.stem + "_chunk.json")
            chunks_path.write_text(json.dumps(chunks, indent=2), encoding="utf-8")

            print(f" {len(chunks)}chunks -> {chunks_path}")
        except Exception as e:
            print(f" FAILED: {e}")

if __name__ == "__main__":
    run_ingestion()
import os
os.environ["TORCHDYNAMO_DISABLE"] = "1"  # skip C++ compiler requirement on Windows

from pathlib import Path
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend


def _build_converter() -> DocumentConverter:
    pdf_options = PdfPipelineOptions()
    pdf_options.do_ocr = False
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=pdf_options,
                backend=PyPdfiumDocumentBackend,  # avoids the memory bug above
            )
        }
    )


def load_document(file_path: str):
    result = _build_converter().convert(file_path)
    return result.document


def save_as_markdown(doc, file_path: str, output_dir: str = "data/processed") -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / (Path(file_path).stem + ".md")
    output_path.write_text(doc.export_to_markdown(), encoding="utf-8")
    return output_path


if __name__ == "__main__":
    test_file = "data/raw/dc26s016.pdf"
    doc = load_document(test_file)
    saved_path = save_as_markdown(doc, test_file)
    print(f"Saved structured output to: {saved_path}")
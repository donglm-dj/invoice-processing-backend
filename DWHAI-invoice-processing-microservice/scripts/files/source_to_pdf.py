import logging
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate

# ---------- Logging Setup ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

# File extensions we care about
TARGET_EXTS = {".ipynb", ".py", ".ts", ".tsx", ".js", ".jsx"}


def file_to_pdf(src_path: Path, dst_path: Path):
    """Convert one source file to a PDF."""
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(dst_path), pagesize=A4)

    with src_path.open("r", encoding="utf-8", errors="ignore") as f:
        code = f.read()

    elements = [
        Paragraph(f"Source: {src_path}", styles["Title"]),
        Preformatted(code, styles["Code"]),
    ]
    doc.build(elements)
    logging.info("Created PDF: %s", dst_path)


def convert_all(base_folder: str):
    """
    Recursively find all target files under base_folder
    and save their PDFs to base_folder/pdf/<deepest_folder>__<filename>.pdf
    """
    base = Path(base_folder).resolve()
    pdf_root = base / "pdf"
    pdf_root.mkdir(exist_ok=True)

    files = [
        f
        for f in base.rglob("*")
        if f.suffix.lower() in TARGET_EXTS and f.name != "__init__.py"
    ]
    logging.info("Found %d target files in %s", len(files), base)

    for i, src_file in enumerate(files, start=1):
        # Get deepest folder name
        deepest_folder = src_file.parent.name
        filename = src_file.stem  # without extension

        pdf_name = f"{deepest_folder}__{filename}.pdf"

        target_pdf = pdf_root / pdf_name
        target_pdf.parent.mkdir(parents=True, exist_ok=True)

        logging.info(
            "[%d/%d] Converting %s -> %s", i, len(files), src_file, target_pdf.name
        )

        file_to_pdf(src_file, target_pdf)

    logging.info("✅ Conversion complete. PDFs stored in: %s", pdf_root)


if __name__ == "__main__":
    convert_all(r"F:\02.Projects\AI_AGENTS\DWHAI-invoice-processing-microservice\app")

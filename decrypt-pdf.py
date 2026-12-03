#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "pymupdf==2.2",
#     "pymupdf4llm==2.2",
# ]
# ///
"""Extract PDF Markdown using filename-prefix passwords; optionally save PDFs."""

import argparse
import logging
from pathlib import Path
import sys

import pymupdf
import pymupdf4llm


PASSWORD_FILE = Path(__file__).resolve().parent / "pwd.txt"
OUTPUT_POSTFIX = "_unpass"
logger = logging.getLogger("decrypt-pdf")


def load_passwords(path: Path) -> dict[str, str]:
    passwords = {}
    try:
        file = path.open(encoding="utf-8-sig")
    except FileNotFoundError:
        logger.warning("Password file not found: %s", path)
        return passwords
    with file:
        for line_no, raw_line in enumerate(file, 1):
            line = raw_line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "=" not in line:
                logger.warning("Invalid password entry at line %d", line_no)
                continue
            prefix, password = line.split("=", 1)
            prefix = prefix.strip().casefold()
            if not prefix:
                logger.warning("Empty prefix at line %d", line_no)
                continue
            if prefix in passwords:
                raise ValueError(f"Duplicate prefix at line {line_no}")
            passwords[prefix] = password
    logger.info("Loaded %d password mapping(s)", len(passwords))
    return passwords


def find_password(source: Path, passwords: dict[str, str]) -> str | None:
    filename = source.stem.casefold()
    prefix = max((key for key in passwords if filename.startswith(key)),
                 key=len, default=None)
    return passwords[prefix] if prefix is not None else None


def write_output(output: Path, content: bytes) -> str:
    try:
        file = output.open("xb")
    except FileExistsError:
        logger.info("Skipped existing output: %s", output)
        return "skipped"
    try:
        with file:
            file.write(content)
    except Exception:
        # Only remove the new file opened by this call, never a prior output.
        output.unlink(missing_ok=True)
        raise
    logger.info("Created: %s", output)
    return "success"


def document_markdown(doc: pymupdf.Document) -> str:
    markdown = pymupdf4llm.to_markdown(
        doc, use_ocr=False, write_images=False, show_progress=False,
    )
    if "\ufffd" not in markdown or not pymupdf4llm._use_layout:
        return markdown

    # The legacy engine can read text that the layout engine loses.
    pymupdf4llm.use_layout(False)
    try:
        fallback = pymupdf4llm.to_markdown(doc, write_images=False, show_progress=False)
    except Exception as exc:
        logger.warning("Alternate Markdown extraction failed (%s)", type(exc).__name__)
        return markdown
    finally:
        pymupdf4llm.use_layout(True)
    if fallback.strip() and "\ufffd" not in fallback:
        return fallback
    return markdown


def extract_markdown(doc: pymupdf.Document, output: Path) -> str:
    if output.exists():
        logger.info("Skipped existing output: %s", output)
        return "skipped"
    try:
        markdown = document_markdown(doc)
        if not markdown.strip():
            logger.error("No text extracted: %s", output)
            return "failed"
        replacements = markdown.count("\ufffd")
        if replacements:
            logger.warning("Markdown contains %d unreadable characters: %s",
                           replacements, output)
        return write_output(output, markdown.encode("utf-8"))
    except Exception as exc:
        logger.error("Markdown failed: %s (%s)", output, type(exc).__name__)
        return "failed"


def save_unprotected_pdf(doc: pymupdf.Document, output: Path) -> str:
    if output.exists():
        logger.info("Skipped existing output: %s", output)
        return "skipped"
    try:
        content = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE)
        return write_output(output, content)
    except Exception as exc:
        logger.error("PDF save failed: %s (%s)", output, type(exc).__name__)
        return "failed"


def process_pdf(source: Path, passwords: dict[str, str],
                save_pdf: bool, pdf_only: bool) -> str:
    try:
        with pymupdf.open(source) as doc:
            was_protected = bool(doc.needs_pass)
            if was_protected:
                password = find_password(source, passwords)
                if password is None:
                    logger.error("No matching password prefix: %s", source)
                    return "failed"
                if not doc.authenticate(password):
                    logger.error("Password rejected: %s", source)
                    return "failed"
                logger.info("Authenticated: %s", source)
            else:
                logger.info("Password not required: %s", source)

            results = []
            if not pdf_only:
                results.append(extract_markdown(doc, source.with_suffix(".md")))
            if save_pdf or pdf_only:
                if was_protected:
                    output = source.with_name(f"{source.stem}{OUTPUT_POSTFIX}.pdf")
                    results.append(save_unprotected_pdf(doc, output))
                else:
                    logger.info("PDF save skipped; no opening password: %s", source)
                    results.append("skipped")
            if "failed" in results:
                return "failed"
            return "success" if "success" in results else "skipped"
    except Exception as exc:
        logger.error("Cannot process: %s (%s)", source, type(exc).__name__)
        return "failed"


def find_pdf_files(directory: Path, recursive: bool) -> list[Path]:
    candidates = directory.rglob("*") if recursive else directory.iterdir()
    return sorted(
        (path for path in candidates
         if path.is_file() and path.suffix.casefold() == ".pdf"
         and not path.stem.casefold().endswith(OUTPUT_POSTFIX)),
        key=lambda path: str(path).casefold(),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract PDF Markdown using filename-prefix passwords.",
    )
    parser.add_argument("directory", type=Path, help="Directory containing PDFs.")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="Include subdirectories.")
    parser.add_argument("--password-file", type=Path, default=PASSWORD_FILE,
                        help="Password mappings (default: pwd.txt beside script).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save-pdf", action="store_true",
                      help="Also save password-free copies of protected PDFs.")
    mode.add_argument("--pdf-only", action="store_true",
                      help="Save password-free copies without Markdown extraction.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    try:
        directory = args.directory.expanduser().resolve()
        if not directory.is_dir():
            logger.error("Invalid directory: %s", directory)
            return 1
        passwords = load_passwords(args.password_file.expanduser().resolve())
        files = find_pdf_files(directory, args.recursive)
    except (OSError, UnicodeError, ValueError) as exc:
        # Config parse errors contain line numbers, never password values.
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        logger.error("Cannot load configuration or scan directory: %s", detail)
        return 1

    logger.info("Directory: %s; recursive: %s; Markdown: %s; save PDF: %s",
                directory, args.recursive, not args.pdf_only,
                args.save_pdf or args.pdf_only)
    stats = {"success": 0, "skipped": 0, "failed": 0}
    for index, source in enumerate(files, 1):
        logger.info("[%d/%d] Processing: %s", index, len(files), source)
        result = process_pdf(source, passwords, args.save_pdf, args.pdf_only)
        stats[result] += 1
    logger.info("Total: %d; Success: %d; Skipped: %d; Failed: %d",
                len(files), stats["success"], stats["skipped"], stats["failed"])
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())

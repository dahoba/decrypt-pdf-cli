# Verification results

Verified on 2026-12-03 in the user's Windows workspace.

## Environment

- Windows x86-64; Python 3.12.16.
- uv 0.11.7.
- PyMuPDF 2.2, pymupdf4llm 2.2, pymupdf-layout 2.2.
- Python and dependencies were installed under `work/`; no private PDF files used.
- Script metadata requires Python >=3.11 because the pinned libraries require it.

## Automated tests

**23 tests passed in 30.804 seconds; exit code 0.**

Final command, run from the workspace root with workspace-local uv cache and
Python installation directories:

```powershell
uv run --offline --python work/.venv/Scripts/python.exe --with pymupdf==2.2 --with pymupdf4llm==2.2 python -m unittest discover -s outputs/tests -v
```

The reusable command for a downloaded copy is in `README.md`. The complete final
test output is in `test-run.log`.

Coverage includes:

- Plain PDF extraction when the password file is absent.
- AES-256 protected PDF extraction with no intermediate PDF by default.
- Longest, case-insensitive prefix selection; case-sensitive passwords preserving
  leading/trailing spaces, `=`, and `#`.
- Wrong password and unmatched prefix failures while other files continue.
- Missing password file with protected input.
- Markdown plus password-free PDF, and PDF-only mode; plain-PDF save skips.
- Byte-for-byte preservation of protected originals and existing output files.
- Reopening saved PDF copies with no password and no encryption; content checked.
- Existing Markdown does not block a requested PDF copy.
- Recursion off/on, uppercase PDF extensions, generated-file exclusion, reruns.
- Default password-file location beside a copied script, independent of working directory.
- UTF-8 BOM, comments, malformed mappings, duplicate prefixes.
- Corrupt PDF isolation, blank extraction failure, PDF saving despite blank extraction.
- Empty directory, invalid directory, incompatible CLI flags and exit codes.
- Simulated stale existence checks for both output types, confirming exclusive
  creation preserves a competing file's bytes.
- Simulated partial disk-write failure, confirming the newly created file is removed.
- Output path occupied by a directory, confirming its contents are preserved.

The 19 initial integration tests were run before implementation: 17 failed and
one errored because the script did not exist (the syntax-error exit-code test
coincidentally passed with the absent-script exit code). After implementation,
all 19 passed. Four further output-safety tests also passed, giving the final 23.

## Direct PEP 723 uv execution

`uv run ... outputs/decrypt-pdf.py --help` completed with exit code 0 using the
script's inline dependencies. An initial offline dependency-resolution attempt
failed before cache preparation; network-enabled resolution succeeded. A later
full run worked offline with the populated workspace cache:

```powershell
uv run --offline --python work/.venv/Scripts/python.exe outputs/decrypt-pdf.py work/uv-smoke --password-file work/uv-smoke/pwd.txt --save-pdf
```

Result: **Total: 2; Success: 2; Skipped: 0; Failed: 0**, exit code 0.
Independent checks confirmed text in both generated Markdown files, text and
no encryption in the protected PDF's output copy, a still-protected source PDF,
and no redundant PDF copy for the plain source.

## Review and limits

An independent read-only code review identified a Python version requirement
mismatch. It was corrected from >=3.10 to >=3.11 before final verification.
No other blocking review findings remained.

The safety tests simulate competing output creation and a disk-write failure;
they are not real full-disk, power-loss, or arbitrary concurrent-mutation tests.
Writes are exclusive but not atomically published. Abrupt termination can leave
a partial output. Another application must not replace output paths during
failure cleanup.

OCR is disabled. Real bank statements, scanned documents, complex layouts,
non-English text, large-file performance, non-AES-256 encryption, older Python
versions and non-Windows platforms were not verified. Review representative
real outputs before relying on extraction quality. See `README.md` for details.

## Thai text fallback verification

The updated suite passed all 25 tests in 35.624 seconds. Two regression tests
cover recovery from the alternate engine and retention of the primary result
when the alternate also contains replacement characters.

An in-memory comparison with three affected local PDFs recovered Thai text
with no replacement characters in one PDF. Two PDFs still had unreadable
glyphs. The comparison did not rewrite the existing Markdown files.

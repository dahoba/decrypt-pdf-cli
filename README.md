# PDF decryption and Markdown extraction

This CLI processes PDFs in a directory. It extracts Markdown from plain PDFs
and authenticates protected PDFs using filename-prefix passwords. Original PDFs
are preserved. Existing outputs are skipped, with exclusive creation also
preventing overwrite when another process creates an output during processing.

## Run

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```powershell
uv run decrypt-pdf.py "D:\Documents\Statements"
uv run decrypt-pdf.py "D:\Documents\Statements" -r
uv run decrypt-pdf.py "D:\Documents\Statements" --save-pdf
uv run decrypt-pdf.py "D:\Documents\Statements" --pdf-only
uv run decrypt-pdf.py "D:\Documents\Statements" --password-file "D:\Secrets\pwd.txt"
```

The script has PEP 723 inline dependencies. uv installs the pinned PyMuPDF 2.2
and pymupdf4llm 2.2 packages and their dependencies. Python 3.11 or later is
required by these versions; uv can select a suitable Python automatically.
The first run requires package downloads. No API key is required.

## Password file

Copy `pwd.example.txt` to `pwd.txt` beside the script. Edit its example entries.
By default the script uses that location, regardless of the current directory.
An explicit relative `--password-file` path is relative to the current directory.

```text
BANK=short-example
BANK_CREDIT=CaseSensitive=Example#
```

`bank_credit_202611.pdf` uses `BANK_CREDIT`. Matching uses the filename stem,
ignores case, and selects the longest prefix. A rejected password does not fall
back to shorter prefixes. Passwords remain case-sensitive and are never logged.

The file is UTF-8 (an optional BOM is accepted). Split each entry at the first
`=`. Spaces around the prefix are ignored. Every character after `=` is part of
the password, including spaces, more `=` characters, `#`, and quotation marks.
Do not add quotes unless the password contains them. Blank lines and lines whose
first non-space character is `#` are ignored. Invalid entries are warned about
by line number and skipped. Duplicate prefixes, including case variants, stop
the run with exit code 1. An empty password value is allowed.

A missing password file is a warning. Plain PDFs are still processed. Protected
PDFs with no matching prefix or a rejected password fail individually, and the
script continues with the remaining PDFs. Other password-file read or encoding
errors stop the run before processing.

## Outputs and logs

| Mode | Markdown | Password-free PDF |
| --- | --- | --- |
| Default | `name.md` for plain and protected PDFs | None |
| `--save-pdf` | `name.md` for plain and protected PDFs | `name_unpass.pdf` for protected PDFs |
| `--pdf-only` | None | `name_unpass.pdf` for protected PDFs; plain PDFs skipped |

Outputs are written beside each source. The two output flags are mutually
exclusive. A PDF is considered protected when PyMuPDF reports that an opening
password is required (`needs_pass`). Owner-only restrictions with an empty user
password do not require authentication and follow the plain-PDF behavior.

Extensions are matched without case sensitivity. Files whose stems end in
`_unpass`, ignoring case, are excluded from input, including user-created files
with that suffix. This prevents generated files being processed again.
Without `-r`, only the specified directory is scanned.

Logs go to standard error and include each file, authentication result, output
result, and final counts. Counts are per input PDF: a failed requested operation
makes that input failed; otherwise any created output makes it successful;
otherwise it is skipped. Outputs are independent: an existing Markdown file
does not prevent PDF creation, and a Markdown error does not prevent PDF saving.

| Exit code | Meaning |
| --- | --- |
| 0 | No failures; includes existing outputs, plain PDF-only skips, and empty directories |
| 1 | Invalid directory, configuration/scan error, or at least one PDF processing failure |
| 2 | Invalid command-line syntax |

## Tests

The tests generate their own plain and AES-256 protected PDFs in temporary
directories beside the script. They do not need private PDFs or real passwords.

From the directory containing `decrypt-pdf.py`, run:

```powershell
uv run --script decrypt-pdf.py --help
uv run --with "pymupdf==2.2" --with "pymupdf4llm==2.2" --python 3.12 python -m unittest discover -s tests -v
```

See `TEST-RESULTS.md` for the actual verification results and environment.

## Limits

- Text extraction only: OCR is explicitly disabled. Scanned PDFs need an existing
  text layer. Blank extraction is a failure and creates no Markdown file.
- If the layout engine produces `�`, the script tries the alternate Markdown
  engine. It uses the alternate result only when it contains content and no
  replacement characters. Layout can differ. The script warns if any `�`
  remain. PDFs with missing character mappings may need Thai OCR or a corrected
  source PDF.
- Images are not exported or embedded. Complex tables, columns, unusual fonts,
  non-English layouts, forms, and very large files need review on representative PDFs.
- Markdown and serialized PDF data are held in memory. Large files can need
  substantial memory. Processing is sequential.
- Existing output content is not validated or refreshed. Rename or remove an old
  output yourself before rerunning if you want a new extraction.
- Exclusive creation prevents overwrite, but writes are not an atomic publish.
  An abrupt stop can leave a partial output, which the next run will skip. Ordinary
  write failures trigger cleanup of the new file. Do not replace output paths
  from another application during processing, particularly during error cleanup.
- Recursive directory enumeration follows Python pathlib behavior; directory
  symlink traversal and inaccessible subdirectories can vary by platform/Python
  version. This was tested on Windows with Python 3.12.
- The test suite uses synthetic text PDFs. It does not establish extraction
  quality for your real statements, all encryption types, or every operating system.
- Passwords are stored as plain text in the mapping file. Keep this file private.

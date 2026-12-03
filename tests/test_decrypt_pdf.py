import hashlib
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf


SCRIPT = Path(__file__).resolve().parents[1] / 'decrypt-pdf.py'


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=SCRIPT.parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdfs = self.root / 'pdfs'
        self.pdfs.mkdir()
        self.passwords = self.root / 'pwd.txt'
        self.passwords.write_text('BANK=short\nBANK_CREDIT= SeCrEt=42# \n', encoding='utf-8')

    def pdf(self, name, password=None, text='Synthetic statement content'):
        path = self.pdfs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open() as doc:
            page = doc.new_page()
            if text:
                page.insert_text((72, 120), text)
            options = {} if password is None else dict(
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw=password, owner_pw='owner-for-tests',
            )
            doc.save(path, **options)
        return path

    def run_cli(self, *args, script=SCRIPT, use_password_file=True):
        command = [sys.executable, str(script), str(self.pdfs)]
        if use_password_file:
            command += ['--password-file', str(self.passwords)]
        return subprocess.run(command + list(args), text=True, capture_output=True,
                              cwd=self.root, timeout=120)

    def test_plain_markdown_without_password_file(self):
        self.pdf('plain.PDF')
        self.passwords.unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Synthetic statement content', (self.pdfs / 'plain.md').read_text())
        self.assertFalse((self.pdfs / 'plain_unpass.pdf').exists())

    def test_protected_longest_case_insensitive_prefix_preserves_password(self):
        source = self.pdf('bAnK_cReDiT_Nov.pdf', ' SeCrEt=42# ')
        before = hashlib.sha256(source.read_bytes()).digest()
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Synthetic statement content', source.with_suffix('.md').read_text())
        self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), before)
        self.assertNotIn('SeCrEt', result.stdout + result.stderr)
        self.assertFalse(source.with_stem(source.stem + '_unpass').exists())

    def test_wrong_missing_and_unmatched_passwords_continue(self):
        self.pdf('BANK_wrong.pdf', 'correct')
        self.pdf('unknown.pdf', 'correct')
        self.pdf('plain.pdf')
        result = self.run_cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse((self.pdfs / 'BANK_wrong.md').exists())
        self.assertFalse((self.pdfs / 'unknown.md').exists())
        self.assertTrue((self.pdfs / 'plain.md').exists())
        self.assertIn('Failed: 2', result.stderr)
        self.assertNotIn('correct', result.stderr)

    def test_missing_file_fails_protected_only(self):
        self.pdf('BANK.pdf', 'short')
        self.passwords.unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('No matching password prefix', result.stderr)

    def test_save_pdf_and_markdown_and_original_preserved(self):
        source = self.pdf('BANK.pdf', 'short')
        before = source.read_bytes()
        self.pdf('plain.pdf')
        result = self.run_cli('--save-pdf')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'BANK.md').exists())
        self.assertTrue((self.pdfs / 'plain.md').exists())
        self.assertFalse((self.pdfs / 'plain_unpass.pdf').exists())
        with pymupdf.open(self.pdfs / 'BANK_unpass.pdf') as doc:
            self.assertFalse(doc.needs_pass)
            self.assertIsNone(doc.metadata['encryption'])
            self.assertIn('Synthetic statement content', doc[0].get_text())
        self.assertEqual(source.read_bytes(), before)

    def test_pdf_only_plain_is_skipped(self):
        self.pdf('BANK.pdf', 'short')
        self.pdf('plain.pdf')
        result = self.run_cli('--pdf-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'BANK_unpass.pdf').exists())
        self.assertEqual(list(self.pdfs.glob('*.md')), [])
        self.assertFalse((self.pdfs / 'plain_unpass.pdf').exists())
        self.assertIn('Skipped: 1', result.stderr)

    def test_existing_outputs_preserved(self):
        self.pdf('BANK.pdf', 'short')
        (self.pdfs / 'BANK.md').write_bytes(b'keep markdown')
        (self.pdfs / 'BANK_unpass.pdf').write_bytes(b'keep pdf')
        result = self.run_cli('--save-pdf')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.pdfs / 'BANK.md').read_bytes(), b'keep markdown')
        self.assertEqual((self.pdfs / 'BANK_unpass.pdf').read_bytes(), b'keep pdf')
        self.assertIn('Skipped: 1', result.stderr)

    def test_existing_markdown_does_not_block_pdf_output(self):
        self.pdf('BANK.pdf', 'short')
        (self.pdfs / 'BANK.md').write_text('keep')
        result = self.run_cli('--save-pdf')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'BANK_unpass.pdf').exists())
        self.assertEqual((self.pdfs / 'BANK.md').read_text(), 'keep')

    def test_recursion_uppercase_extension_and_generated_files_ignored(self):
        self.pdf('root.pdf')
        self.pdf('sub/deep.PDF')
        self.pdf('sub/old_UNPASS.PDF')
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.pdfs / 'sub/deep.md').exists())
        result = self.run_cli('-r')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'sub/deep.md').exists())
        self.assertFalse((self.pdfs / 'sub/old_UNPASS.md').exists())

    def test_rerun_does_not_process_generated_pdf(self):
        self.pdf('BANK.pdf', 'short')
        self.assertEqual(self.run_cli('--save-pdf').returncode, 0)
        result = self.run_cli('--save-pdf')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Total: 1', result.stderr)
        self.assertIn('Skipped: 1', result.stderr)
        self.assertFalse((self.pdfs / 'BANK_unpass.md').exists())

    def test_default_password_file_beside_script_not_working_directory(self):
        local_script = self.root / 'tool' / 'decrypt-pdf.py'
        local_script.parent.mkdir()
        shutil.copy2(SCRIPT, local_script)
        (local_script.parent / 'pwd.txt').write_text('BANK=short\n')
        self.passwords.write_text('BANK=wrong\n')
        self.pdf('BANK.pdf', 'short')
        result = self.run_cli(script=local_script, use_password_file=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'BANK.md').exists())

    def test_duplicate_prefix_is_configuration_error(self):
        self.passwords.write_text('BANK=short\nbank=other\n')
        self.pdf('plain.pdf')
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('Duplicate prefix', result.stderr)
        self.assertFalse((self.pdfs / 'plain.md').exists())

    def test_bom_comments_and_malformed_lines(self):
        self.passwords.write_text('# comment\n\ninvalid\n=bad\n BANK =short\n',
                                  encoding='utf-8-sig')
        self.pdf('bank.pdf', 'short')
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.pdfs / 'bank.md').exists())
        self.assertIn('line 3', result.stderr)
        self.assertNotIn('=bad', result.stderr)

    def test_corrupt_pdf_does_not_stop_other_files(self):
        (self.pdfs / 'a_bad.pdf').write_bytes(b'not a pdf')
        self.pdf('z_good.pdf')
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.pdfs / 'z_good.md').exists())
        self.assertIn('Failed: 1', result.stderr)

    def test_blank_pdf_has_no_markdown_output(self):
        self.pdf('blank.pdf', text='')
        result = self.run_cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse((self.pdfs / 'blank.md').exists())

    def test_blank_extraction_failure_still_saves_pdf(self):
        self.pdf('BANK.pdf', 'short', text='')
        result = self.run_cli('--save-pdf')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue((self.pdfs / 'BANK_unpass.pdf').exists())

    def test_empty_directory_success(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Total: 0', result.stderr)

    def test_invalid_directory(self):
        self.pdfs.rmdir()
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', result.stderr)

    def test_invalid_cli_combination(self):
        result = self.run_cli('--save-pdf', '--pdf-only')
        self.assertEqual(result.returncode, 2)


class OutputSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('decrypt_pdf', SCRIPT)
        cls.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.cli)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=SCRIPT.parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def document(self):
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 120), 'Output safety text')
        self.addCleanup(doc.close)
        return doc

    def test_markdown_race_does_not_overwrite(self):
        output = self.root / 'existing.md'
        output.write_bytes(b'existing markdown')
        # Model a file created after the precheck but before exclusive creation.
        with patch.object(Path, 'exists', return_value=False):
            result = self.cli.extract_markdown(self.document(), output)
        self.assertEqual(result, 'skipped')
        self.assertEqual(output.read_bytes(), b'existing markdown')

    def test_markdown_recovers_thai_lost_by_layout_engine(self):
        output = self.root / 'thai.md'
        with patch.object(self.cli.pymupdf4llm, 'to_markdown',
                          side_effect=['\ufffd\ufffd\ufffd', 'ภาษาไทย']):
            result = self.cli.extract_markdown(self.document(), output)
        self.assertEqual(result, 'success')
        self.assertEqual(output.read_text(encoding='utf-8'), 'ภาษาไทย')

    def test_markdown_preserves_primary_if_fallback_still_has_replacements(self):
        output = self.root / 'partial-thai.md'
        with patch.object(self.cli.pymupdf4llm, 'to_markdown',
                          side_effect=['ภาษาไทย\ufffd\ufffd', 'ไทย\ufffd']):
            with self.assertLogs(self.cli.logger, level='WARNING'):
                result = self.cli.extract_markdown(self.document(), output)
        self.assertEqual(result, 'success')
        self.assertEqual(output.read_text(encoding='utf-8'), 'ภาษาไทย\ufffd\ufffd')

    def test_pdf_race_does_not_overwrite(self):
        output = self.root / 'existing.pdf'
        output.write_bytes(b'existing pdf')
        with patch.object(Path, 'exists', return_value=False):
            result = self.cli.save_unprotected_pdf(self.document(), output)
        self.assertEqual(result, 'skipped')
        self.assertEqual(output.read_bytes(), b'existing pdf')

    def test_partial_write_failure_removes_only_new_output(self):
        output = self.root / 'partial.md'
        real_open = Path.open

        class FailingWriter:
            def __enter__(self):
                self.file = real_open(output, 'xb')
                return self

            def write(self, content):
                self.file.write(content[:3])
                raise OSError('simulated full disk')

            def __exit__(self, *args):
                self.file.close()

        with patch.object(Path, 'open', return_value=FailingWriter()):
            with self.assertRaises(OSError):
                self.cli.write_output(output, b'complete output')
        self.assertFalse(output.exists())

    def test_output_directory_is_preserved(self):
        output = self.root / 'occupied.md'
        output.mkdir()
        (output / 'keep').write_bytes(b'keep')
        result = self.cli.extract_markdown(self.document(), output)
        self.assertEqual(result, 'skipped')
        self.assertEqual((output / 'keep').read_bytes(), b'keep')


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""
Test encrypted ZIP: 1) encryption works, 2) time for small files is reasonable.
Uses the same tool_zip_files as production (autofabric.tools.impl).
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

import pytest

from autofabric.tools import impl


def test_zip_encryption_works_and_timing():
    """Create small files, zip with password, verify content and measure time."""
    with tempfile.TemporaryDirectory(prefix="zip_enc_test_") as tmp:
        root = Path(tmp)
        # Create 5 small PDF-like files (small content)
        file_rows = []
        for i in range(5):
            fpath = root / f"doc_{i}.pdf"
            fpath.write_text(f"dummy pdf content {i}\n" * 10, encoding="utf-8")
            file_rows.append({"pdf_file": str(fpath)})

        zip_path = str(root / "out.zip")
        password = "test-pass-123"

        # Time the encrypted zip (same code path as workflow)
        t0 = time.perf_counter()
        out = impl.tool_zip_files(
            file_rows=file_rows,
            zip_path=zip_path,
            expected_count=5,
            file_field="pdf_file",
            password=password,
            progress_callback=None,
        )
        elapsed = time.perf_counter() - t0

        assert out["zip_file"] == zip_path
        assert out["files"] == 5
        assert Path(zip_path).exists()

        # Verify we can open with password and list names
        try:
            import pyzipper
        except ImportError:
            pytest.skip("pyzipper not installed")
        with pyzipper.AESZipFile(zip_path, "r") as zf:
            zf.setpassword(password.encode("utf-8"))
            names = zf.namelist()
        assert set(names) == {f"doc_{i}.pdf" for i in range(5)}

        # Small files: expect well under 1 second (often < 0.1s)
        assert elapsed < 5.0, f"Encrypted zip took {elapsed:.2f}s for 5 small files (expected < 5s)"
        print(f"Encrypted zip: 5 small files in {elapsed:.3f}s")

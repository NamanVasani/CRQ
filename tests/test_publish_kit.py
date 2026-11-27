"""S5-T3: the public export copies only the EDA files, nothing private from CRQ."""
import pytest

from analytics import export_public


def test_export_copies_only_the_eda_files(tmp_path):
    files = export_public.export(tmp_path / "cve-eda")
    assert files == sorted([".gitignore", "README.md", "requirements.txt", "analytics/01_cve_eda.ipynb",
                            "analytics/__init__.py", "analytics/run_notebook.py", "ml/__init__.py",
                            "ml/build_dataset.py", "ml/download.py"])
    assert "ml/data/" in (tmp_path / "cve-eda" / ".gitignore").read_text()


def test_exported_code_imports_nothing_from_crq_app(tmp_path):
    export_public.export(tmp_path / "x")
    for path in (tmp_path / "x").rglob("*.py"):
        text = path.read_text()
        assert "from app" not in text and "import app" not in text, path


def test_exported_files_hold_no_secrets_or_local_paths(tmp_path):
    export_public.export(tmp_path / "x")
    for path in (tmp_path / "x").rglob("*"):
        if path.is_file():
            text = path.read_text(errors="ignore")
            for bad in ["/Users/", "API_KEY", "token", "evergreen.db", "localhost:8002"]:
                assert bad not in text, (path, bad)


def test_export_refuses_a_non_empty_folder_or_one_inside_crq(tmp_path):
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "f").write_text("x")
    with pytest.raises(SystemExit, match="not empty"):
        export_public.export(tmp_path / "busy")
    with pytest.raises(SystemExit, match="outside"):
        export_public.export(export_public.ROOT / "exports" / "cve-eda")

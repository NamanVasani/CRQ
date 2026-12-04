"""S10-T2: the pilot anonymiser hides names and owners, keeps what CRQ needs, and its output still imports."""
import csv
import io

import pytest

from app.inventory.anonymise import anonymise, main
from app.inventory.csv_import import COLUMNS, template_csv


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_names_and_owners_are_replaced_consistently():
    text, key = anonymise(template_csv())
    rows = _rows(text)
    assert [r["asset_name"] for r in rows] == ["Asset 1", "Asset 1", "Asset 2"]
    assert [r["owner"] for r in rows] == ["Owner A", "Owner A", "Owner B"]
    assert ("Asset 1", "Office website") in key and ("Owner B", "Ramesh") in key
    for real in ("Office website", "Accounts PC", "Priya", "Ramesh"):
        assert real not in text


def test_software_and_rupee_numbers_are_kept():
    before, after = _rows(template_csv(friendly=False)), _rows(anonymise(template_csv())[0])
    keep = [c for c in COLUMNS if c not in ("asset_name", "owner")]
    assert [[r[c] for c in keep] for r in before] == [[r[c] for c in keep] for r in after]
    assert list(after[0].keys()) == list(COLUMNS)


def test_empty_owner_stays_empty_and_formula_escape_is_read():
    text, _ = anonymise("asset_name,asset_type,criticality,internet_facing,owner,product\r\n"
                        "'=Server,server,high,no,,Nginx\r\n")
    row = _rows(text)[0]
    assert row["asset_name"] == "Asset 1" and row["owner"] == ""


def test_owner_codes_go_past_z():
    lines = "".join(f"PC{i},desktop,low,no,Person{i},Chrome\r\n" for i in range(28))
    rows = _rows(anonymise("asset_name,asset_type,criticality,internet_facing,owner,product\r\n" + lines)[0])
    assert rows[25]["owner"] == "Owner Z" and rows[26]["owner"] == "Owner AA"


def test_not_an_inventory_file_is_refused():
    with pytest.raises(ValueError):
        anonymise("name,phone\r\nA,1\r\n")
    with pytest.raises(ValueError):
        anonymise("")


def test_anonymised_file_still_imports(stored_db):
    from sqlalchemy.orm import Session

    from app.inventory.csv_import import import_csv
    with Session(stored_db) as db:
        result = import_csv(db, 1, anonymise(template_csv())[0].encode())
    assert result["ok"] and result["imported_assets"] == 2 and result["imported_software"] == 3


def test_command_line_writes_shared_file_and_private_key(tmp_path, capsys):
    source, target, key = tmp_path / "mine.csv", tmp_path / "shared.csv", tmp_path / "key.csv"
    source.write_text(template_csv())
    assert main([str(source), str(target), "--key", str(key)]) == 0
    assert "Priya" not in target.read_text() and "Priya" in key.read_text()
    assert "Keep" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main([str(source), str(source), "--key", str(key)])

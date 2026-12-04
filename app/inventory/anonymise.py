"""Pilot helper (S10-T2): make an inventory CSV safe to share before a pilot sends it to anyone.

    python -m app.inventory.anonymise my_assets.csv shared.csv --key my_key.csv

Replaces every asset name with "Asset 1", "Asset 2", ... and every owner with "Owner A", "Owner B", ...
(the same name always gets the same code, so assets with several programs stay together). The software
columns, the asset type, criticality, internet-facing flag and the ₹ loss numbers are kept, because CRQ
needs them to find holes and explain the ₹ risk. The key file (code -> real name) is written separately
and must stay on the pilot's own machine; it is never needed by CRQ. Runs fully offline.
"""
import argparse
import csv
import io
import string
import sys

from app.inventory.csv_import import ALIASES, MAX_BYTES, header_key, unescape_cell


def _owner_code(n):
    letters = string.ascii_uppercase
    code = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        code = letters[rest] + code
    return f"Owner {code}"


def anonymise(text):
    """Return (anonymised_csv_text, key_rows). key_rows are (code, real_name) pairs."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("the file is empty")
    header = [ALIASES.get(header_key(h), header_key(h)) for h in reader.fieldnames]   # R1-C: plain or old column names
    if "asset_name" not in header:
        raise ValueError("no asset_name column: is this a CRQ inventory CSV?")
    assets, owners = {}, {}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    for raw in reader:
        row = {h: (v or "").strip() for h, v in zip(header, raw.values())}
        name = unescape_cell(row["asset_name"])
        if name:
            row["asset_name"] = assets.setdefault(name, f"Asset {len(assets) + 1}")
        owner = unescape_cell(row.get("owner", ""))
        if owner:
            row["owner"] = owners.setdefault(owner, _owner_code(len(owners)))
        writer.writerow([row[h] for h in header])
    key = [(code, real) for real, code in assets.items()] + [(code, real) for real, code in owners.items()]
    return out.getvalue(), key


def main(argv=None):
    parser = argparse.ArgumentParser(description="Anonymise a CRQ inventory CSV before sharing it.")
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--key", required=True, help="where to write the code -> real-name key (keep it private)")
    args = parser.parse_args(argv)
    if len({args.source, args.target, args.key}) != 3:
        parser.error("source, target and key must be three different files")
    with open(args.source, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        parser.error("file is larger than CRQ's 1 MB import limit")
    try:
        text, key = anonymise(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        parser.error(str(exc))
    with open(args.target, "w", newline="", encoding="utf-8") as f:
        f.write(text)
    with open(args.key, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\r\n")
        writer.writerow(("code", "real_name"))
        writer.writerows(key)
    print(f"Done: {args.target} is safe to share. Keep {args.key} private (it holds the real names).")
    return 0

if __name__ == "__main__":
    sys.exit(main())

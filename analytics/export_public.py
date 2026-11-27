"""Copy the EDA into a stand-alone folder, ready to become the PUBLIC repo (S5-T3).

Run:  .venv/bin/python -m analytics.export_public ~/Desktop/PROJECT/cve-eda

CRQ itself is private, so only these files are copied (nothing else from CRQ):
the notebook, its runner, the dataset builder, a README and a requirements file.
The data is not copied: readers rebuild it with `python -m ml.build_dataset --download`.
This script never pushes anything; publishing is Naman's step.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {
    "analytics/01_cve_eda.ipynb": "analytics/01_cve_eda.ipynb",
    "analytics/run_notebook.py": "analytics/run_notebook.py",
    "analytics/__init__.py": "analytics/__init__.py",
    "ml/__init__.py": "ml/__init__.py",
    "ml/download.py": "ml/download.py",
    "ml/build_dataset.py": "ml/build_dataset.py",
    "analytics/publish/README.md": "README.md",
    "analytics/publish/requirements.txt": "requirements.txt",
    "analytics/publish/gitignore.txt": ".gitignore",
}


def export(target):
    target = Path(target).expanduser().resolve()
    if target == ROOT or ROOT in target.parents:
        raise SystemExit("Choose a folder outside the CRQ repo.")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty; choose a new folder.")
    for source, name in FILES.items():
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, destination)
    return sorted(str(p.relative_to(target)) for p in target.rglob("*") if p.is_file())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for name in export(sys.argv[1]):
        print(name)

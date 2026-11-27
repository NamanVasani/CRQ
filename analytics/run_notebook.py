"""Run a notebook top to bottom in this Python process and save its outputs (text + charts).

Run:  .venv/bin/python -m analytics.run_notebook analytics/01_cve_eda.ipynb

Why not Jupyter? This runner needs no Jupyter server or kernel (so no network ports):
it executes each code cell in order, in one shared namespace, like "Restart & Run All".
Any error stops the run, so a green run means the notebook works from scratch.
Set CVE_EDA_DATA to point the notebook at another data folder (the tests use a tiny one).
"""
import base64
import contextlib
import io
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import nbformat  # noqa: E402
from nbformat.v4 import new_output  # noqa: E402


def run(path, save=True):
    notebook = nbformat.read(path, as_version=4)
    namespace = {"__name__": "__main__"}
    for count, cell in enumerate((c for c in notebook.cells if c.cell_type == "code"), start=1):
        outputs, figures = [], []

        def show(*args, **kwargs):
            for number in plt.get_fignums():
                buffer = io.BytesIO()
                plt.figure(number).savefig(buffer, format="png", dpi=90, bbox_inches="tight")
                figures.append(base64.b64encode(buffer.getvalue()).decode())
            plt.close("all")

        plt.show = show
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            exec(compile(cell.source, f"<cell {count}>", "exec"), namespace)
        show()
        if stdout.getvalue():
            outputs.append(new_output("stream", name="stdout", text=stdout.getvalue()))
        outputs += [new_output("display_data", data={"image/png": png, "text/plain": "<Figure>"}) for png in figures]
        cell.outputs, cell.execution_count = outputs, count
    if save:
        nbformat.write(notebook, path)
    return notebook


if __name__ == "__main__":
    run(sys.argv[1])
    print(f"ran {sys.argv[1]} top to bottom: no errors")

# S5-T3 evidence: publish the EDA

**Date:** 28 November 2026 · **Branch:** `s5-t3-publish-kit`

## Status: the publish kit is ready · publishing itself is waiting for Naman ⏳

Publishing needs **your** accounts (GitHub public repo, Kaggle, LinkedIn) and **your** takeaways (S5-T2), so Claude built everything up to the "publish" button and stopped there. Nothing has been made public.

## What was built

- **`analytics/export_public.py`**: `python -m analytics.export_public <new folder>` copies **only** the EDA files into a new folder, ready to become the public repo: the notebook, its runner, the dataset builder, a README, `requirements.txt` and `.gitignore`. Nothing else from the private CRQ repo, and no data. It never pushes anything.
- **`analytics/publish/`**: the public repo's README (with data sources and the NVD credit line), `requirements.txt` and `.gitignore`.
- **Tests:** `tests/test_publish_kit.py` (4 tests): only the listed files are copied, the code imports nothing from CRQ's `app`, there are no local paths, secrets or CRQ database names in the files, and the export refuses a non-empty folder or a folder inside CRQ.

## Your steps (Naman), in order

1. **Finish S5-T2 first:** write the 6 takeaways and the 3 findings in the notebook, then run it again:
   `.venv/bin/python -m analytics.run_notebook analytics/01_cve_eda.ipynb`
2. **Make the public folder:**
   `.venv/bin/python -m analytics.export_public ~/Desktop/PROJECT/cve-eda`
   Open it and read every file before publishing (it's going public).
3. **Public GitHub repo** (free):
   ```sh
   cd ~/Desktop/PROJECT/cve-eda
   git init && git add . && git commit -m "CVE EDA: NVD + KEV + EPSS"
   gh repo create NamanVasani/cve-eda --public --source . --push
   ```
4. **Kaggle** (free account): New Notebook → File → Import Notebook → upload `analytics/01_cve_eda.ipynb`. Turn **Internet on** in the notebook settings (phone verification needed) and add a first cell `!python -m ml.build_dataset --download` after cloning your public repo, *or* upload `ml/data/processed/*.parquet` as a Kaggle Dataset and set `CVE_EDA_DATA` to its folder. Then Save Version → set to Public.
5. **LinkedIn post:** 3 findings in your words, plus both links. Skeleton:
   > I analysed 413,855 CVEs with the CISA KEV list and EPSS scores to check whether CVSS severity predicts real exploitation.
   > 1. ✍️ your finding
   > 2. ✍️ your finding
   > 3. ✍️ your finding
   > Notebook: <GitHub link> · <Kaggle link>
6. **Links in CRQ:** CRQ has no `README.md` yet. Add one (or ask Claude) with a "Public analysis" section holding both links; the landing page comes later.
7. **Check:** open both links in a private browser window, logged out.

## Links (fill in after publishing)

| Where | Link | Opens logged out? |
|---|---|---|
| GitHub (public repo) | ⏳ | ⏳ |
| Kaggle | ⏳ | ⏳ |
| LinkedIn post | ⏳ | ⏳ |
| Linked in CRQ README | ⏳ | n/a |

**Understand it:** which of your 6 findings would surprise a bank's IT head most?

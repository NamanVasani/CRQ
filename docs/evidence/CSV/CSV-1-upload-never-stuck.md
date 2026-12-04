# CSV-1: an upload that never gets stuck, with live progress and a preview

## What happened
Naman uploaded his list of 50 websites (My Business → Upload a list). It "got stuck".

## Root cause (found by reproducing it)
I recreated his file exactly (`tests/fixtures/owner_upload_50.csv`, 50 rows; the 5 rows we had match byte for byte)
and uploaded it in a real (hidden) browser on a temporary database, also with a copy of the live threat-data cache.

- **The server never hung.** It answered in well under a second, every time, with "422: not accepted". The live
  app's log confirms it: every upload of his file got 422, and the **same browser connection sent the upload 6 times
  in a row** — he clicked Upload again and again because the screen looked frozen.
- **Why it looked frozen:**
  1. The whole file was refused because 12 rows said `Low` (CRQ only knew critical/high/medium).
  2. The screen showed no "working…" sign (the "Saving…" bar only appears after 300 ms, and the answer came
     faster), no headline like "nothing was saved", just a list of row messages under the button.
  3. Clicking again produced **exactly the same text**, so nothing visibly changed. It felt like nothing happened.
- **Hidden problems behind it (would have bitten next):** the `Server` column was ignored, the single `version`
  column (the server's version, e.g. Apache 2.4.63) would have been put on WordPress, there was no loss figure
  so the risk would show ₹0, and the import ran inside the web server's main loop, so a big import would freeze
  the whole site for everyone while risk was recalculated.

## What changed
1. **Background job.** The file is sent, CRQ answers at once with a job id, and the screen asks for progress twice
   a second: Uploading file → Reading 50 rows → Checking rows (12/50) → Matching software → (preview) →
   Saving 50 systems → Checking for known problems → Updating your risk → Done. Each step gets a ✓ and a count.
   Cancel button; clear error + "Try again"; if the server stops answering or nothing moves for 90 s the screen
   says so (and the server itself marks a job silent for 2 minutes as failed). Saved threat-data copies are used;
   online NVD look-ups are queued for the background; the risk is recalculated **once** at the end. The old
   import route also now runs off the main loop.
2. **Preview before saving.** One line per system: System, Programs + versions, How important, Internet, Loss
   size, Problems (red, plain words). The owner can rename, change importance/internet, or untick a row.
   "Save N systems" counts live. Bad rows never block good rows; skipped rows are listed afterwards with the reason.
3. **Forgiving reading.** `Low` is now a real importance level (attack base rate 0.1/yr, half of medium; default
   loss half of "Small"). Existing data is unchanged. Any case; Yes/No/Y/N/true/false; extra program columns
   (Server, Web server, Database, OS, Framework, Website / web app) become more software on the same system. A
   single `version` column next to software + server → the preview asks which one it belongs to, defaulting to
   the server when the versions look like server versions (Apache 2.4.x, Nginx 1.x, Jetty 9–12, Tomcat, IIS,
   Caddy, Gunicorn, Puma…) and says why. Columns that only repeat another (`Website / web app` = `product`) or
   double up (`Type` next to `asset_type`) are ignored and listed under "Notes about your file". No loss → the
   default size from importance and turnover (critical Large, high Medium, medium Small, low Very small), shown as
   "default".
4. **Clean card.** Title + "Download template", one line of what to do, the drop zone, then progress/preview.
   The 3-step list and the technical note are gone.

## What the owner sees now (screenshots in this folder)
`CSV-1-0-start` → `1-uploading` → `2-reading` → `3-checking-rows` → `4-matching` → `5-preview` (50 ready, version
question set to "The server") → `6-known-problems` → `7-updating-risk` → `8-done` ("Done: 50 systems saved with 100
programs"). Also `9-preview-problems` (bad rows highlighted) and `10-error-retry`.

## Tests
- `tests/test_csv1_upload.py` (7): the 50-row file → 50 systems, 100 programs, version on the server (Jetty
  12.0.16 on Jenkins, Apache 2.4.63 on WordPress), Low saved, default losses > ₹0, risk calculated, < 20 s; version
  to the app instead; fix/skip rows; unreadable files; cancel, stall, other organisations; viewers refused.
- `tests/test_csv1_browser.py` (4, Playwright): clean card; full import in the browser (≈2 s); every step shown
  and photographed; inline fix, cancel, error + Try again, lost connection.

## Not done / open
- Jobs are kept in memory: if CRQ restarts during an upload, the screen says "upload again" (nothing half-saved).
- The advanced Inventory screen's older CSV import is unchanged except it accepts Low and no longer blocks the site.
- 50 of the 100 programs are recognised; Jetty, Caddy, Gunicorn, Puma, Embedded Tomcat etc. are saved but can't
  be checked for known problems until they are added to the catalogue.

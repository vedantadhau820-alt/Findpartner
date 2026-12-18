# FindPartner map search hotfix

Apply over the Validation and Maps patch. Back up any local data before redeploying. Copy these files into the project directory containing app.py and restart Flask. For Render, push to the connected branch, check that the latest commit deploys, then hard-refresh the listing form. No new dependency, key or database migration is needed.

Find on map now allows a 15-second upstream timeout. The public Photon demo service can still be slow or unavailable. If you previously set PHOTON_URL to a blank value, search is disabled. Remove that override to use the default public endpoint for occasional demo searches. The server logs the error type and HTTP status when available, without recording the search address in that warning.

Choose on map opens a regional overview without saving an assumed location. Zoom in with + or pinch, then tap a nearby public landmark. The coordinates fill automatically. The tiles still require internet access. Alternatively, search the address in Google Maps, copy the coordinate pair, then use Paste a Google Maps coordinate pair and Use coordinates. Only share public landmark details. Check the chosen pin before saving.

Tests: python -m unittest discover -s tests and python tests/browser_location.py with Playwright and Chromium. Browser checks simulate success and timeout with external tiles blocked.

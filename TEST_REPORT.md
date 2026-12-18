# FindPartner — Test report

**Environment:** Python 3.12, Flask 3.1, Flask-SQLAlchemy 3.1, SQLite temporary/file databases,
Chromium headless. Tests run on the packaged source in the development workspace.

## Automated integration results — 28/28 passed

Run: `python -m unittest discover -s tests -v`

| Test | Result |
|---|---|
| Registration, normalized unique email, invalid login, CSRF, rotated session, logged-out and admin gating | PASS |
| Listing creation, editing, rent/location/category/sharing filters, sorting, saving/unsaving, owner-only actions | PASS |
| Invalid listing payloads and capacity, rent, deposit, coordinate and facility validation | PASS |
| Safe photo rejection and valid JPEG upload | PASS |
| Compatibility extremes, valid answers, self-match exclusion | PASS |
| Four-stage booking, visit-only approval, final offer, full-listing discovery, duplicate confirmation, occupancy, delete safeguards | PASS |
| Concurrent confirmations for one vacancy: one success, one conflict, one stay and member | PASS |
| Exact decimal split, historical snapshot after membership changes, group authorization, ledger, CSV | PASS |
| Admin review, verification reset, agreement authorization/acceptance, duplicate reviews and verified-resident review | PASS |
| SQLite persistence across application restart | PASS |
| Duplicate requests and cancellation after visit/offer | PASS |
| Roommate-opening listing filter | PASS |
| Render protected templates and navigation | PASS |
| One-paisa remainder is assigned deterministically and sums exactly | PASS |
| Roommate acceptance controls on Matches and Requests, recipient-only approval, reverse-duplicate protection, accepted connection to separate property visit and final booking | PASS |
| Roommate decline and new request | PASS |
| Convenience scoring (nearest facilities, missing categories, zero/unknown distinction, sorting) and visibility on board, saved homes and dashboard | PASS |
| Convenience score automatically recalculates after an owner edits facility distances | PASS |
| Accepted roommate move-in, explicit consent, owner authorization, occupancy, one group, historic and future expense splits | PASS |
| Already-counted resident conversion (including owner opt-in), no additional occupancy and capacity validation | PASS |
| Duplicate move-in invitations, cancellation and nonresident owner exclusion | PASS |
| Unrelated property and another active confirmed residence rejected | PASS |
| Concurrent move-in and final booking compete for final vacancy; exactly one succeeds | PASS |
| Extended facility categories: create, edit, display, validation and unchanged rating denominator | PASS |
| Chat: accepted consent, CSRF, ownership, private history, escapes, unread and withdrawal | PASS |
| Pair-level block/unblock, reverse-block protection, server rate limit | PASS |
| Approved property chat, listing deletion preserves history, app restart persistence | PASS |
| Pagination and older messages | PASS |

## Additional checks

| Check | Result |
|---|---|
| Python source compilation and JavaScript syntax | PASS |
| Seed a fresh SQLite database | PASS (24 fictional users, 36 homes (36/36 with complete convenience ratings), 9 stays, 16 additional visits, 4 personal roommate requests, 8 groups, 24 expenses) |
| Migrate earlier Submission Edition database, rerun migration | PASS; preserved 24 users, 36 listings, 24 expenses, 24 shares, 8 stays |
| SMTP reminder dry-run | PASS; no email transmitted |
| Chromium 1440×1000 | PASS: login, discovery, keyword search, property details, pin/dashboard/matches/requests/expenses/saved/quiz/admin pages; no horizontal document overflow or uncaught JS errors |
| Chromium 390×844 | PASS: same routes, mobile filter toggle, no horizontal document overflow or uncaught JS errors |
| Desktop and mobile screenshots | Visually inspected; mobile navigation layout and filter placement improved and rechecked |
| Updated Chromium roommate + convenience smoke test at 1440×1000 and 390×844 | PASS: rating appears on every discovery card, accept recipient request, follow Request visit to property form, show detail rating, no horizontal document overflow or uncaught JS errors |
| Updated Chromium move-in UI at 1440×1000 and 390×844 | PASS: three-account invitation, roommate acceptance, owner confirmation, group member counts, future bill split, preserved historic bill, no horizontal document overflow or uncaught JS errors |
| New chat migration on previous demo schema, run twice | PASS: all original rows in all 14 tables unchanged; 2 chat tables created |
| Fresh demo seed with expanded facilities | PASS: 36 listings, 324 fictional nearby facilities |
| Chromium 1440×1000 and 390×844, facilities and chat | PASS: create property with railway/DMart/mall, accepted pair messages, polling, unread badge, block and no document overflow or uncaught JS errors |
| Live MySQL database | NOT RUN — configure a local MySQL server and run a separate demo smoke test |
| Real SMTP delivery, external map tile availability | NOT RUN — depend on external services/network |

The tests are integration/smoke checks, not a comprehensive security audit or all-device
compatibility certification. SQLite and MySQL use different locking implementation;
MySQL behavior must be verified separately. Use fictional inputs and do not deploy
this college demo to real rental users without additional production safeguards.

## Reproduction

Install requirements, run the unittest command above. Optional real-browser check uses
`python -m pip install playwright` and `python -m playwright install chromium`
(or set BROWSER_EXECUTABLE to your installed executable), and requires a seeded demo
database. Run `python tests/browser_check.py`; it boots its own local server.

The move-in patch also includes python tests/browser_move_in.py, an isolated
three-account browser smoke test using a temporary database at desktop/mobile sizes.

Run the isolated new UI check with python tests/browser_chat.py (Playwright and Chromium required).

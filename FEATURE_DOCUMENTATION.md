# FindPartner | Feature and architecture documentation

## System overview
A single account can be a renter and a listing owner. Authentication is required
for browsing/listing; onboarding uses the lifestyle quiz. Admin authority is an
independent server-granted role.

```
HTML/CSS/JS + Jinja2 templates
             |
Flask pages and JSON endpoints (app.py)
             |
Business rules (services.py) + SQLAlchemy models (models.py)
             |
       SQLite or MySQL
```

- Flask pages render Jinja templates. JS handles API forms, photo uploads, quiz,
  dynamic facility fields, shared expense preview and optional map rendering.
- Session cookies store the authenticated user ID and a random CSRF token. Passwords
  are hashed via Werkzeug. Login rotates session data.
- Listing photos are decoded, re-encoded as JPEG, resized and stripped of metadata.
- Flask-SQLAlchemy uses parameterized ORM queries. Role, ownership and group membership
  checks are enforced on the server; client fields cannot set verification/admin status.
- SQLite enables foreign keys and acquires a write lock before critical operations.
  MySQL uses row locks for confirmation, capacity and membership changes.

## Data model (16 tables)

| Table | Purpose and key relationships |
|---|---|
| users | Unique normalized email; hashed password; name; area; admin and reminder flags |
| listings | Owner → users; title/type/rent/deposit/capacity/current residents/sharing/amenities/photo |
| places | Facility → listing; category, distance, optional latitude/longitude |
| reviews | Listing and author; unique per listing/author; resident label |
| stays | Listing + confirmed resident; unique listing/user pair |
| quiz_answers | One JSON answer record per user; eight values 0–2 |
| connection_requests | Sender, recipient, optional listing; visit/roommate/move-in status and confirmation status |
| saved_homes | Composite user/listing key; shortlist |
| agreements | Listing/author → clauses, creation date; immutable versions |
| signatures | Agreement/user unique pair and UTC acknowledgement timestamp |
| flats | One expense group per linked listing |
| flat_members | Composite flat/user; confirmed resident membership |
| expenses | Flat and payer; Decimal amount; label/category, date, due date |
| expense_shares | Composite expense/user; permanent Decimal share, reminder timestamp |
| chat_messages | Sender/recipient foreign keys, message body, UTC timestamp, read timestamp; pair and unread indexes |
| chat_blocks | Composite blocker/blocked user key; block timestamp; either side can pause messaging |

Legacy compatibility: columns called `college` internally now store area/city,
not a college restriction. Owner-entered residents are counted but do not receive
accounts or expense-group membership automatically. New expense groups contain only
confirmed residents.

## Booking state machine
```
Pending visit
  ├─ decline/cancel
  └─ accepted visit (no reservation)
        ├─ withdraw/cancel
        └─ offered final booking
              ├─ declined/cancelled
              └─ confirmed by renter
                    → confirmed stay
                    → occupancy recalculated
                    → group created/specified and membership added
```
A confirmed booking is protected from deletion. A full listing cannot receive new
visit requests or final confirmations. Multiple offers may be outstanding, but they
do not reserve a vacancy. At confirmation the transaction checks the renter and
listing again before increasing occupancy. The first successful confirmation obtains
the last vacancy; other offers then fail with a helpful conflict. A renter can have
one active confirmed stay at a time in this demonstration. Move-out/release and
post-confirmation cancellation require a future audited workflow.

```
occupied = existing resident count + confirmed stay count
vacancies = max(0, capacity - occupied)
```

Default discovery only displays available properties. Owners, saved homes and the
explicit availability filter can still view fully booked listings, preserving history.
Single sharing marks private sleeping space and may include multiple private spaces
when the property has more than one available room. The listing is not a seat-level
inventory.

## Roommate compatibility

For each of eight quiz questions, answer codes range from 0 to 2. Maximum possible
difference = 8 × 2 = 16.

```
compatibility = round(100 × (1 - sum(abs(a_i-b_i)) / 16))
```

Identical responses are 100%, maximum differences 0%. Major conflicts are questions
with a difference of 2. Users never appear in their own matches. Scores are suggestions,
not guarantees. Users can also publish roommate openings while offering a room.

## Roommate request and visit workflow

A personal connection has pending → accepted or declined/cancelled states, separate
from property bookings. The Roommates and Requests pages show the incoming recipient's
accept/decline controls, a sender's pending status, and the accepted state. Reciprocal
duplicate requests for the same pair are prevented. Both sides can end an accepted
connection. Published available homes can be opened using Request visit. The separate
visit → approval → final offer → confirmation workflow remains the ordinary way to
book a property. No home listed means no property visit option.

### Confirmed roommate move-in

An accepted connection alone does not grant access to expenses. A property owner or
confirmed resident invites the connected account to their home. The invitee accepts
the move-in invitation, then the owner confirms residence. The state is stored in
the existing connection_requests table (kind move_in; accepted consent plus confirmed
booking status). The same enrollment service used by final booking creates the
confirmed stay and expense-group membership atomically. An existing counted
resident is converted rather than added to occupancy a second time. A resident owner
can explicitly convert their own counted place too; nonresident owners are excluded.
Duplicate requests, another active confirmed home, unapproved requests and capacity
violations are rejected. Future expense splits include the new member without
modifying historical shares. No schema migration is required.

## Convenience rating

The calculated field `Listing.convenience` uses the existing `places` records.
For each of Medical/pharmacy, Hospital and Public transport, use the nearest distance.
Bus stops, metro and railway stations qualify as public transport. Scores per category:

| Reported distance | Points |
|---|---:|
| 0–250 m | 10 |
| 251–500 m | 8 |
| 501–1,000 m | 6 |
| 1,001–2,000 m | 4 |
| 2,001–5,000 m | 2 |
| Over 5,000 m | 0 |

Overall score = (pharmacy points + hospital points + transport points) ÷ 3, rounded
to one decimal. Missing categories contribute zero **coverage-adjusted** points
and are shown as not reported; if none are known, the rating is Not rated. The
detail page exposes the nearest facility and distance for each group. Sorting
prioritizes complete data, then the highest score, before partial and unknown listings.
The score updates when facilities change; no migration or separate rating table is
needed. Distances are provided by listing owners and are not verified, live travel
measurements or a safety rating.

## Expanded facility catalog

The shared catalog in facilities.py drives create/edit dropdowns, API validation,
and detail-page category labels. Existing bus and railway category values still
work. The additional shopping, food, banking, recreation, education and everyday
services are displayed with recorded distances; they do not change the original
three-category convenience denominator. Auto/taxi stands count as transport.
Demo distances are fictional; no facility search or external geolocation is performed.

## Private chat

Chat replaces contact-by-email buttons on accepted requests, matching cards and
property details. One conversation per account pair is unlocked by an accepted
roommate connection, property visit or move-in invitation. No new listing booking,
occupancy or expense membership is created when sending a message.

- Authenticated users can only retrieve their own pair's messages. The server
  derives the sender from the session, authorizes every read and write and
  checks CSRF on mutations. A past conversation remains viewable when consent
  ends; without an accepted connection new messages cannot be sent.
- Plain text only (1–1000 characters), rendered with template escaping and
  DOM textContent. Limit: 12 sent messages per account per rolling minute.
- Block/unblock applies to the whole account pair, not to a single listing.
  Only the account that created a block can remove it. A block in either
  direction prevents new messages; existing records remain intact.
- Messages are indexed by sender/recipient and unread status. The latest 100
  appear in the conversation; the Older messages link accesses earlier pages.
  Open conversations use short polling every four seconds, not WebSockets.
  Timestamps use UTC. Incoming messages are marked read on opening a thread.
- Existing data is unaffected by the additive migration in migrate_chat.py.
  Property deletion does not delete chat history because no chat row references
  the listing or request. Without another accepted connection the chat becomes
  read-only. Administrators have no special chat history access.

Limitations: no end-to-end encryption, attachments, real-time push, or production
moderation. Use fictional accounts and content for college demonstrations.

## Expenses

A group unlocks after final booking or accepted, owner-confirmed move-in, not merely owner visit approval or roommate connection acceptance. Confirmed
resident accounts are its members. A ₹100.00 bill with three members is split as
₹33.34, ₹33.33 and ₹33.33, in stable user-ID order. Integer paise are allocated exactly;
Decimal is used on the server and persisted in Numeric(10,2) columns. The shares
are snapshots: a new member never changes a previously recorded expense. Net balance =
amount paid minus actual stored shares. A positive balance means receivable, negative
means owed; no transfer is made. CSV includes one row per share. Current-month and
overall summaries use the expense date. Email notices require opt-in and configured SMTP.

## Key route families
| Routes | Purpose / permissions |
|---|---|
| /login, /signup; /api/login, /api/signup | Registration and login; CSRF on writes |
| /, /listing/<id>, /api/listings | Browse and search; protected |
| /pin, /listings/<id>/edit, /api/listings/<id>/photo | Create and owner-only edit/photo |
| /saved, /saved/<id> | Current user's shortlist |
| /quiz, /api/quiz, /matches | Lifestyle survey/self-excluding matches |
| /requests, /requests/send, /requests/<id>/status, /requests/<id>/booking | Participant-only workflow |
| /chat, /chat/<id> | Own accepted or historical conversations |
| /api/chat/<id>/messages, /api/chat/<id>/read, /chat/<id>/block | Session-scoped messages, read state and blocking |
| /flat, /flat/export, /api/flats/<id>/expenses, /api/flats/<id>/ledger | Confirmed resident-only expenses |
| /listing/<id>/agreement, /api/agreements/<id>/sign | Owner/confirmed resident-only rules |
| /admin, /admin/listings/<id> | Server-granted admin-only review |
| /dashboard, /profile/edit | Own data and owner-management controls |

## Limitations and future enhancements

- SQLite end-to-end tested; MySQL configuration/locking logic included, not live-tested.
- Maps use Leaflet + OpenStreetMap online, with listing-supplied coordinates and a
  facility list fallback. The mapping service is not geocoding or physical inspection.
- SMTP and payment reminder scheduling require configuration. No real money transfer.
- Manual verification is content review only; no identity or physical property certification.
- Demonstration photos are public-domain illustrative images, not real advertised rentals.
- Accounts may only maintain one active booking. Move-out and settlement/payment records,
  messaging, contact verification, multiple individual room inventory, moderation and
  automated deployment are future work.
- A full booking can't be cancelled via the UI, preventing silent loss of historical data.
- Old unlinked flat groups and missing historical share records are preserved and require
  migration review, never silently rewritten.
- Secure production deployment needs HTTPS, stronger anti-abuse controls, email validation
  by confirmation, monitoring and privacy safeguards.


## Database relationships (ER overview)

```mermaid
erDiagram
    USERS ||--o{ LISTINGS : owns
    USERS ||--o| QUIZ_ANSWERS : completes
    USERS ||--o{ CONNECTION_REQUESTS : sends_or_receives
    LISTINGS ||--o{ CONNECTION_REQUESTS : concerns
    USERS ||--o{ REVIEWS : writes
    LISTINGS ||--o{ REVIEWS : receives
    LISTINGS ||--o{ PLACES : has
    USERS ||--o{ SAVED_HOMES : saves
    LISTINGS ||--o{ SAVED_HOMES : shortlisted
    USERS ||--o{ STAYS : books
    LISTINGS ||--o{ STAYS : accommodates
    LISTINGS ||--o{ AGREEMENTS : defines
    USERS ||--o{ SIGNATURES : acknowledges
    AGREEMENTS ||--o{ SIGNATURES : records
    LISTINGS ||--o| FLATS : group
    FLATS ||--o{ FLAT_MEMBERS : includes
    USERS ||--o{ FLAT_MEMBERS : joins
    FLATS ||--o{ EXPENSES : tracks
    USERS ||--o{ EXPENSES : pays
    EXPENSES ||--o{ EXPENSE_SHARES : splits
    USERS ||--o{ EXPENSE_SHARES : owes
```

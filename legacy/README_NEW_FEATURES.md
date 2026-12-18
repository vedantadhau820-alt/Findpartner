# FindPartner – visit requests, booking, occupancy, amenities and expense splitting

## Upgrade existing installation
1. **Back up your database** before changing anything.
2. Extract this ZIP, keeping your existing `.env` configuration and uploads.
3. Install dependencies: `pip install -r requirements.txt`.
4. Run `python migrate_features.py` **once** to add the new fields to your existing MySQL database.
5. Start: `python app.py`.

For a new install, `python app.py` creates tables automatically. `migrate_features.py` is for upgrading existing installations.

## New flow
- Owners publish a listing with **total room capacity**, **existing resident count**, and available amenities.
- Everyone sees capacity, occupied places, and vacancies on listing cards and detail pages.
- **Send Request** means *visit request*, not a booking. Owner approval allows a property visit only.
- After the visit, the owner chooses **Send final booking offer** in My Requests.
- The visitor can **Confirm final booking** or decline. Only confirmation creates an active stay, reduces vacancy, and automatically enrolls the visitor in the listing's expense group.
- Expenses are split among the confirmed members in that group's database membership. Each expense stores a **snapshot of per-member shares**, so joining later does not rewrite past expenses.
- Owners can adjust existing residents and amenities in My Account.

## Important limitation
The owner-entered `existing_residents` count is used to display occupancy but **does not create accounts** for these residents or enroll them in the expense group. To share expenses with existing residents, they must be represented by confirmed accounts. Historical expenses created before this upgrade do not have share snapshots and retain the legacy equal-share calculation.

## Existing listings
Old listings are initialized with capacity 1 and 0 existing residents by default. Owners should update occupancy and amenities in **My Account** before accepting new booking offers.

## Security and financial note
This is a household expense tracker, not a payment gateway. Booking confirmation does not charge money or execute a legal rental agreement. Confirm details offline before moving in.

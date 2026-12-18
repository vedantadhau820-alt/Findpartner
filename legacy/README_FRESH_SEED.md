# Fresh demo seed (destructive)

**WARNING:** This removes ALL rows from FindPartner application tables, including real user accounts, listings, reviews, requests and expenses. It does not drop database tables. Back up MySQL first.

Run from the FindPartner directory:

```bash
python migrate_features.py
python seed_fresh.py --reset --yes
python app.py
```

Demo login: `fresh.demo01@example.com` / `DemoPass123!`

Creates 24 fictional users, 36 properties with capacity and amenity flags, visit requests, 8 confirmed bookings, and linked expense groups with saved shares. Existing residents entered as counts are not represented as user accounts in expense groups.

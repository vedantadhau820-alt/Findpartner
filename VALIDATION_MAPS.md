# FindPartner validation and location patch

Install over the Chat and Facilities edition. Back up your project, database and uploaded photos before replacing files. Copy the contents into the folder containing app.py, keeping subfolders. No migration, reseeding, additional packages, API keys or billing account are required.

For Render, commit the changed files to the connected branch and deploy with the existing commands. A redeploy can discard local SQLite files and uploads on an ephemeral filesystem. Save anything you need first. Keep .env and database files out of Git.

## Registration

Use a name with letters and an email such as name@example.org. The registration policy accepts common ASCII mailbox formats, including plus tags, with a dotted domain and an alphabetic suffix of two or more characters. It checks syntax and duplicates only. It does not verify mailbox ownership. New passwords require 8–128 characters, a letter, a digit from 0 to 9 and a special character. Whitespace and hidden control characters are rejected. The signup form requires matching confirmation. Existing API clients may omit the confirmation field. Existing account passwords are unchanged.

## Listing location

Use List your place or Edit property. Enter a public landmark or neighbourhood plus city and choose Find on map. The address is sent to Photon for lookup only on request. Review the first match, choose a different result, click the preview or drag the marker. Saved listings display the public address, latitude, longitude and a link to the same point on Google Maps. Changing the address in the form clears stale coordinates. Manual pairs are supported, including zero. A location may be omitted. The existing area field stores the public address.

Use fictional examples for the demo. Do not enter personal addresses or private details. Coordinates are visible to signed-in listing viewers and may be approximate. Google Maps opens only when a user follows the link. Leaflet uses OpenStreetMap tiles. The browser sends tile requests to OpenStreetMap when displaying a map.

The default Photon public endpoint permits very occasional project searches only. Use it for a small demo. Searches are cached in memory for an hour (up to 128 entries), with a two-second cooldown per process for new searches. Use one worker for the demo. For ongoing traffic, set PHOTON_URL to your own compatible HTTPS search endpoint or set it to an empty string to disable external search. Manual entry remains available. No paid fallback runs.
https://github.com/komoot/photon
https://operations.osmfoundation.org/policies/tiles/
https://developers.google.com/maps/documentation/urls/get-started

## Verification

31 SQLite integration tests passed with python -m unittest discover -s tests -v.
python tests/browser_location.py passed in Chromium at 1440 and 390 pixels wide with a simulated lookup and map tiles blocked. A separate live Photon lookup for a public landmark returned valid coordinates. Live tiles, Google Maps destination rendering, MySQL and Render deployment were not tested.

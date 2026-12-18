# FindPartner: expense and UI update

## Expense access
The Expenses page is locked until the logged-in user has an **accepted room request**.
An accepted request is a connection/booking enquiry, not payment or a legally confirmed lease.

## Adding people
Create a group with one email per input. Use **+ Add another person** for more members.
Your own account is included automatically. Other accounts must exist and have accepted
requests for the same listing. The server reports errors instead of silently skipping emails.

## Splitting
Each expense is paid by the currently logged-in group member, and is automatically
split equally across the group. The monthly and all-time balances show who owes and
who should receive money. Payments themselves are not processed.

## Setup
Keep your existing `.env` and MySQL database. If you have not already run
`mysql_universal_upgrade.sql`, run it once in MySQL Workbench.
Start using `python app.py`. No additional columns are required for this expense update.
Do not overwrite your `.env` or delete your database.

## Note
Existing expense groups created before this update are retained. The new booking gate
applies to creating new groups and accessing the Expenses page. It does not retroactively
validate old memberships.

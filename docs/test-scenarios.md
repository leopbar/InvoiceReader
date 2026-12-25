# Test scenarios

Unit tests check each part alone (README, "Testing"). These scenarios check the whole system: the real
containers (nginx, API, Postgres, backup), with a stand-in for the Anthropic API that can be told to fail.
"Screen" scenarios are done in a browser, "API" ones through nginx with a script.

Run them on a separate stack (`docker compose -p invoicereader-test`, other ports and volumes), never on production data.

| # | Where | Scenario | Expected | Result |
|---|---|---|---|---|
| **Access** | | | | |
| A1 | Screen | Wrong password, then the right one | Reason shown; then the upload page | OK |
| A2 | Screen | Regular user opens `/users` and `/settings` by address | "Access Denied", no data | OK |
| A3 | Screen | Session ends (revoked on the server) while a page is open | Back to login at the next action | OK |
| A4 | API | 11 wrong passwords | Blocked for 15 minutes, other accounts not affected | OK |
| A5 | API | Every private endpoint without a login / as a regular user | 401 / 403 | OK |
| A6 | Screen | Two tabs, sign out in one | The other goes to login at the next action | OK after a fix: the other tab stayed on an error instead of the login |
| **Upload** | | | | |
| U1 | Screen | Digital PDF | Steps advance live, saved, link to the review | OK |
| U2 | Screen | Three files at once: good, not an invoice, good | 2 of 3 saved, the bad one explained | OK after a fix: the summary was green even when files failed |
| U3 | Screen | Unsupported type | Message with the file name, nothing sent | OK after a fix: it was refused in silence |
| U4 | Screen | Password-protected PDF | The reason is shown | OK after a fix: the reason was hidden |
| U5 | API | Empty, 11 MB, 31 pages, fake extension | 400 / 413 with the reason | OK |
| U6 | Screen | Server goes down during processing | Fails with a clear message, page usable again | OK after a fix: the page stayed on "Processing" forever |
| U7 | API | Phone photo, DOCX, CSV, TXT in Latin-1, scanned PDF | Extracted; accents intact | OK |
| U8 | API | Five users upload at the same time | All succeed, other pages stay fast | OK after a fix: 25-page files took 10 s in all, other pages answered in 20 ms (worst 0.3 s) |
| **AI failures** | | | | |
| M1 | API | Main model overloaded | Fallback model answers and is recorded | OK |
| M2 | Screen | Both models overloaded | "AI service is busy" | OK |
| M3 | Screen | Invalid API key | "AI model not configured" | OK |
| M4 | API | Refusal | "declined", no retry | OK |
| M5 | API | Impossible date in the first answer | Corrected by one repair | OK |
| M6 | API | Answer takes 40 seconds | The connection stays open (keepalive) | OK |
| M7 | Screen | Sums that do not match | Saved, with warnings in the review | OK |
| **Review and history** | | | | |
| R1 | Screen | Hover a field | Its place is marked on the right page | OK |
| R2 | Screen | Many-page PDF: next page, zoom, thumbnails | Work, counter correct | OK |
| R3 | Screen | Currency printed as `R$` | History and review open and show the amount | OK after a fix: the whole History page crashed |
| R4 | Screen | `<img onerror>` in the notes, `=HYPERLINK` as supplier | Shown as text; harmless in the CSV | OK after a fix: the CSV kept the formula, and long values were cut in the review |
| R5 | Screen | Columns, copy, CSV | Choice remembered, content correct | OK |
| R6 | Screen | Delete selected invoices | Asks first; rows and files are gone | OK |
| R7 | Screen | Invoice address that does not exist | "Invoice not found" | OK after a fix: server failures also said "not found" |
| R8 | Screen | Phone-size window | Main actions usable | OK after a fix: the review was unreadable and sign-out off screen |
| **Administration** | | | | |
| D1 | Screen | Create, duplicate and remove a user | Works; duplicate explained; own account protected | OK (create and remove on 2026-12-24; duplicate and own account by unit test) |
| D2 | Screen | Change model/effort, save, reload | Kept; the next upload uses them | OK after a fix: the old model was used for up to 30 seconds |
| D3 | API | Save a key | Encrypted in the database, never returned | OK |
| **Operation** | | | | |
| O1 | API | Database stops and returns | Health 503, then recovers by itself | OK after a fix: reloading while the API restarts showed the login screen |
| O2 | API | All containers restart | Data, files and sessions intact | OK |
| O3 | API | Backup, delete everything, restore | Rows and files identical | OK |

Last run: 2026-12-25, all scenarios OK. The answers of the AI were simulated: reading quality with the real Claude was not measured here.

Also found: the first start of Postgres could exceed its time limit on a busy disk and stop the whole start (`docker-compose.yml`, `start_period`).

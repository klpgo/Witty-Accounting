# Release notes

## 2.7.0 2026-12-26

### Changes

- **Email when the Hager fetch keeps failing.** If no fetch from the Hager
  Cloud has succeeded for 24 hours, the issuer gets one email with the last
  successful fetch and the last error message. The next email is sent only
  after a fetch has succeeded again. See the administrator guide,
  section 3.2.
- **`/health` reports the age of the last successful Hager fetch**
  (`hager_last_successful_fetch_at`, `hager_fetch_age_minutes`) while the
  automatic fetch is enabled, for monitoring with e.g. Uptime Kuma. In
  multi-tenant operation the values belong to the tenant of the domain.

### Update

- Migration `f5b7d9f1a3c4`. Run `alembic upgrade head`, in multi-tenant
  operation `python -m scripts.migrate_tenants`.

## 2.6.0 2026-12-26

### Changes

- **Payment reminders.** On the detail page of a finalized invoice,
  administrators can send a payment reminder by email (**Send reminder**).
  Subject and text are set per invoice language under **Settings → Payment
  reminder**, with placeholders for recipient, invoice number, dates, amount,
  portal link and the number of the reminder; without own text a default
  text is used. The invoice PDF is attached (portal customers get the link).
  Witty counts the reminders; number and date appear on the invoice page and
  in the invoice list, for the customer as well. See the administrator
  guide, section 5.2.
- **Send date on the invoice page.** The invoice page shows when the invoice
  was last sent by email (automatically or manually); customers see it too.
  Invoices already delivered by automatic billing get their finalization
  time; for invoices sent manually before this version the date is unknown.
- **The SFTP export is no longer visible to customers**, not even in the
  API response.
- **Configurable file name for the SFTP export**, with placeholders for
  invoice date (`YYYY-MM-DD`), recipient and invoice number, e.g.
  `{rechnungsdatum}-{empfaenger}-{rechnungsnummer}` →
  `2026-12-01-Erika_Mustermann-RE-2026-000001.pdf` (blanks become `_`).
  Without a setting the name stays `<invoice number>.pdf`. See the administrator guide,
  section 2.8.

### Update

- Migrations `c2e4a6b8d0f1` (reminder count per invoice and reminder texts
  in the settings), `d3f5b7c9e1a2` (file name of the SFTP export) and
  `e4a6c8e0f2b3` (send date of invoices). Run `alembic upgrade head`, in multi-tenant operation
  `python -m scripts.migrate_tenants`.

## 2.5.2 2026-12-08

### Fixes

- **SFTP export without year subfolder.** Exported PDF invoices are now
  written directly into the configured target directory instead of a
  subfolder per year, so import folders such as the SeedDMS drop folder can
  delete the files after import.

## 2.5.1 2026-12-08

### Changes

- **Regenerate draft.** A draft that is wrong because of the underlying data
  (e.g. a card assigned to the wrong customer) can be recreated in one step
  for the same customer and service period after the data has been fixed.
  Drafts of automatic billing stay part of their run and are sent to the
  customer for review again (drafts on hold stay on hold). If the new draft
  cannot be created, the previous one stays unchanged.
- **Warning when deleting a draft of automatic billing**, with
  **Regenerate** as the alternative.
- **Cancelled invoices are marked.** In the invoice list, a cancelled
  invoice shows the status **Cancelled**, a struck-through amount and a link
  to its cancellation invoice; a cancellation invoice links to the invoice
  it cancels. An invoice with a cancellation draft shows
  **Cancellation pending** (administrators only). The invoice detail page
  shows the same links.
- **Notes before creating a draft manually:** period not ended yet, open
  charging sessions before the period, an existing draft of the customer in
  the period, or an overlapping automatic billing run (with **Use the run's
  period**). Witty asks for confirmation before creating the draft.

### Fixes

- **Create draft suggests the previous month.** Until now the form
  suggested the current month, so a draft created on 8 December covered
  December: the service period was wrong and the base fee of December was
  billed together with the November charging sessions.

## 2.5.0 2026-11-19

### Changes

- **Shorter lists of charging sessions and invoices.** The lists no longer
  load everything. Charging sessions show the last three months (unbilled
  sessions always), invoices the last twelve months (drafts always). A
  period selection (whole years or all) and **Load older months** show more.
- **No more outdated pages after an update.** The browser could keep an old
  `index.html` and show the previous version of the interface until the page
  was reloaded. `index.html` is now revalidated on every visit, and API
  responses are never cached.

## 2.4.0 2026-11-19

### Changes

- **Charging sessions are billed in the period in which they end.** Until
  now a draft only took sessions that started in the service period, so a
  session across the end of a month (e.g. 31 October 22:00 to 1 November
  02:00) and a session that arrived from the Hager Cloud after the invoice
  of its month were never billed. Now every unbilled session that ended by
  the end of the service period is included, with its actual date.
  Automatic billing also creates a draft for customers whose card
  assignment has ended but who still have such sessions. See the
  administrator guide, section 5.
- **Hager Cloud: charging sessions that are not finished yet.** Until now
  the sync skipped every session without an end time, and a session that
  stayed plugged in for more than 3 days was never fetched. Now Witty stores
  these sessions, shows their state in the list of charging sessions and
  updates them on every fetch until the cable is unplugged; the fetch reaches
  back to the oldest of them (up to 60 days).

  | State in the list | Hager status | Billed? |
  |---|---|---|
  | Charging | `CHARGING` | no |
  | Waiting for PV | `WAIT_PV` | no |
  | Completed (car full, cable still plugged in) | `FULL` | **yes** |
  | To be billed (finished) | `FINISHED` | yes |

  Hager reports no end time while the cable is plugged in. For a completed
  session Witty uses the fetch at which it first saw the session as
  completed as end time; this decides the month in which the session is
  billed. When the cable is unplugged, Hager reports the time of unplugging
  as end time, and Witty takes it over if the session has not been billed
  yet. A billed session is never changed; if Hager reports a different
  energy later, Witty logs a warning. See the administrator guide,
  section 3.1.
- **Clearer status in the list of charging sessions**, each with a tooltip:
  *Charging*, *Waiting for PV*, *Completed*, *To be billed* (formerly
  *Open*), *In invoice draft*, *Invoiced*, *Discarded*.
- The list of charging sessions shows the **cost including VAT** (column
  *Cost*); without VAT (§ 19 UStG) the net amount.

### Database

- Migration `b4d6f8a0c2e5`: Hager status of charging sessions.

## 2.3.0 2026-10-12

### New features

- **Automatic billing** (optional): under **Settings → Automatic billing**,
  Witty creates a combined invoice draft per customer for each weekly,
  monthly or quarterly service period, sends the customers a link to review
  it in the portal and finalizes and delivers the invoices after a
  configurable review period. Customers can put a draft on hold with
  **Question about the invoice draft**; the issuer is notified and finalizes
  it manually, optionally notifying the customer in the same step. Drafts
  can be downloaded as a PDF with a "DRAFT" watermark. See the administrator
  guide, section 5.1.
- **Optional VAT** for small businesses (§ 19 UStG): with **Show VAT** turned
  off, invoices contain no VAT and show an editable note instead; VAT rates
  disappear from the settings. See the administrator guide, section 2.3.
- **Email address of the invoice issuer** in the invoice issuer data, with a
  checkbox to show it on the invoice below the phone number. Until now the
  sender address of the emails always appeared on the invoice.
- **Pro-rata base fee**: automatic billing charges the monthly base fee for
  the days of the service period, so weekly invoices contain the matching
  share. Manual drafts offer the same as an option. Days already charged are
  never charged twice.

- **Delete users** (e.g. on request under the GDPR): under **Users**, an
  administrator can check and delete a user. Charging sessions, base fees,
  card assignments and the account are deleted; invoices and cancellation
  invoices stay in the archive with the stored recipient. Deleted charging
  sessions are not imported again from the Hager Cloud or an XLSX upload.
  See the administrator guide, section 2.10.
- **Retention and deletion**: under **Settings → Retention and deletion**,
  the retention period for invoices is configurable (default 10 years).
  Years whose period has expired can be deleted on request, oldest first:
  invoices, cancellation invoices, PDFs and the charging sessions and base
  fees billed in them. Every run is recorded in a deletion log, the dashboard
  shows a note to administrators when a year has expired, and charging
  sessions from deleted years are no longer imported. See the administrator
  guide, section 2.13.

### Changes

- Success and error messages are shown as a dialog with an **OK** button
  instead of inline above the forms, so they are visible without scrolling.
- **All server messages in the interface language**: error responses of the
  API now carry a `code` and `params` in addition to the English `detail`
  (validation errors per entry in `detail`). The interface takes the text for
  the code from its language files (`apiError.<code>`), including nested
  causes such as the reason an import failed. The stored status of the
  automatic Hager fetch, errors of billing notifications and skipped
  customers of a billing run are translated the same way. `detail` stays
  English for logs and API clients. A test checks that every message in the
  backend has a code (`backend/app/errors.py`) and German and English texts.

- The status of the automatic Hager fetch and of automatic billing (including
  the billing runs) moved from the settings page to the administrators'
  dashboard.
- New menu item **User settings** for users without administrator rights,
  leading to the own account page (as the name at the top right).

- In multi-tenant operation (`TENANCY_ENABLED=true`), a plain `alembic`
  command now stops with a message pointing to `scripts.migrate_tenants`.
  Before, `alembic upgrade head` silently migrated only the database from
  `DATABASE_URL` and left the tenant databases on the old schema.

### Fixes

- When finalizing an invoice, the due date was preset to 14 days instead of
  the payment term configured in the settings. The form now uses the
  configured payment term and follows changes of the invoice date; only a
  manually changed due date is sent.

### Database

- Migration `b8c0d2e4f6a3`: invoices keep working without a user account,
  invoice line items no longer block deleting charging sessions and base
  fees, new table `deleted_charging_sessions`.
- Migration `c9d1e3f5a7b4`: retention settings and table `retention_purges`
  (deletion log).
- Migration `d0e2f4a6b8c1`: table `billing_runs`, review and delivery
  columns on `invoices`, automatic billing settings in `global_settings`.
- Migration `e1f3a5b7c9d2`: base fee entries store the billed part of the
  month (`slice_start`, `slice_end`) for pro-rata base fees; existing entries
  are set to the whole month.
- Migration `f2a4c6e8b0d3`: email address of the invoice issuer
  (`invoice_issuer_email`, `invoice_issuer_email_on_invoice`) and
  `invoices.issuer_email`. The sender address stored in the database is taken
  over and shown on invoices, as before, if no own address was set.
- Migration `a3b5c7d9e1f4`: `global_settings.vat_enabled`,
  `vat_exemption_note`, and `invoices.vat_exempt`, `vat_exemption_note`.
- Apply all six as described in the administrator guide, section 8.

## 2.0.0 2026-10-02

Witty-Accounting 2.0.0 brings automatic synchronization with the Hager Cloud,
a fully bilingual application (German and English), invoices in the
recipient's language, configurable regional settings and a consolidated
database schema. This release combines all changes since 1.2.0, including the
interim versions on the `develop` branch up to 1.5.0.

### Highlights

- **Automatic sync with the Hager Cloud** – charging sessions of all
  wallboxes are fetched on a configurable schedule, e.g. every night.
- **German and English** – the user interface is fully translated; every user
  chooses a language, with a default per installation.
- **Invoices in the recipient's language** – invoice line items, PDF and
  invoice email follow the language of the recipient.
- **Regional settings** – number, date and currency format are configurable;
  the time zone is taken from `TZ`.
- **New documentation** – a concise README and an administrator guide
  covering installation, setup, synchronization, XLSX upload, billing,
  backup and multi-tenant operation.

### New features

**Charging data and synchronization**

- Direct fetch of charging sessions from the Hager Cloud without a browser:
  sign-in, token cache with automatic renewal and re-login on failure.
- Data source is the E3/DC e-mobility interface, which covers all wallboxes of
  an installation including replaced devices.
- Automatic fetch on a schedule ("every N hours starting at HH:MM"); missed
  runs are caught up. Status of the last and next run in the settings.
- Incremental fetch from the last successful fetch with a three-day overlap;
  full reconciliation and fetching a specific period on demand.
- Import rules: charging sessions before the billing start date are never
  imported; optionally, sessions without energy (0 kWh) are skipped.
- JSON import (output of `hager-fetch`) in addition to the XLSX import.
- Imports are serialized per tenant – a manual fetch waits for a running
  automatic fetch.

**Charging sessions and RFID cards**

- RFID numbers are stored with each charging session; sessions that could not
  be assigned are assigned retroactively once a matching card assignment
  exists. The import result explains the cause per RFID number.
- Charging sessions can be discarded (e.g. test charges) and restored; a
  discarded session is not priced, billed or imported again.
- Charging sessions page with statistics (loaded, billed, not billed,
  discarded) and a compact period column.
- Wallbox IDs are stored with each session; names of replaced wallboxes are
  kept.

**Billing and invoices**

- Invoice language is stored with each invoice (recipient's language, otherwise
  the default language); cancellations keep the language of the original
  invoice. Regenerated PDFs are identical to the original.
- Locale and currency are stored with each invoice; table headers in the PDF
  use the invoice currency.
- Energy prices are tariffs with a validity date and can be created in
  advance or changed afterwards, as long as no invoice exists from that date
  on; unbilled charging sessions are recalculated automatically.
- Invoice line items are listed chronologically: each month's base fee
  followed by that month's charging sessions.
- Wallbox names: custom names per wallbox, otherwise the name from the Hager
  Cloud, otherwise a short form of the ID ("ID: ..XXXXX"); long station names
  wrap within their column in the PDF.
- Button to generate a missing PDF for a finalized invoice.
- The service period on invoices shows the last day of service (inclusive).

**Languages and regional settings**

- User interface in German and English: default language per installation,
  personal language per user (profile and user management).
- Number and date format (de-DE, de-AT, de-CH, en-GB, en-US) and currency
  (EUR, CHF, GBP, USD) are configurable. The currency cannot be changed once
  invoices exist; the Girocode requires EUR.
- The time zone of the installation is taken from `TZ`. Witty records the time
  zone of the stored data and rejects imports if `TZ` is changed later.
- Account emails (invitation, password reset) and test emails are bilingual:
  German first, English below.

**Administration and operation**

- Hager Cloud settings: credentials (password stored encrypted), installation
  ID, serial number, connection test, import rules and schedule.
- Natural sort order for charging cards; invoices sorted with drafts first.
- New card assignments start at 00:00 by default. The first day of an
  assignment is only excluded from the base fee when the card is handed over
  from another assignment during that day.
- The start of a card assignment can be changed as long as nothing of it has
  been billed.
- Two-line header: the navigation no longer wraps in either language.

### Changes

- **Server messages are in English.** Error and status messages returned by
  the API, as well as log messages, are now English. The user interface,
  invoices, PDFs and emails are localized as described above.
- The Hager integration is labelled "Hager Cloud" throughout the application.
- "Rechnungsaussteller" is now "Rechnungssteller"; the dashboard section
  "Mitteilung der Administration" is now "Nachrichten".
- **Database migrations consolidated:** the 41 migrations up to 1.5.0 are
  replaced by a single baseline migration that creates the complete schema.
  The schema is identical; this was verified by comparing both on MariaDB.

### Fixes

- Concurrent imports could fail with MariaDB error 1020 ("Record has changed
  since last read"); status updates are now written in separate transactions.
- HTTP client logs no longer contain URLs with sign-in parameters.
- Error messages after finalizing an invoice remain visible.
- Hard-coded German date and number formats in several places now follow the
  configured format.
- Tests can no longer write into a real invoice archive.
- A base fee from a deleted draft or a cancelled invoice kept its old amount
  in the next draft; unbilled base fees are now recalculated.
- Station names on invoices are determined when the draft is created, so
  renamed wallboxes also apply to sessions from cancelled invoices.

### Upgrade notes

**Before upgrading, create a backup** of the database, the invoice archive and
`.env` (see [admin-guide.md](admin-guide.md#6-backup-and-restore)).

1. **Versions older than 1.5.0** must first be upgraded to 1.5.0 and migrated
   with `alembic upgrade head`. The consolidated baseline migration cannot
   upgrade databases that are older than 1.5.0.
2. **Set `TZ`** in `.env` (e.g. `TZ=Europe/Berlin`) if it is not set yet. Do
   not change it afterwards.
3. Build, start and migrate:
   ```bash
   docker compose build
   docker compose up -d
   docker compose run --rm --no-deps backend alembic upgrade head
   ```
   In multi-tenant operation, use
   `docker compose run --rm --no-deps backend python -m scripts.migrate_tenants`.
   Databases on the 1.5.0 schema are already on revision `e5c7a9b1d3f2` and
   need no migration.
4. **Hager Cloud:** enter username, password, installation ID and serial
   number under *Settings → Hager Cloud*, test the connection and enable the
   automatic fetch.
5. Optionally choose the default language, number and date format and
   currency under *Settings*.

**Note for API clients:** error messages in API responses are now English.
Clients that evaluate the message text must be adapted; evaluating the HTTP
status code is recommended.

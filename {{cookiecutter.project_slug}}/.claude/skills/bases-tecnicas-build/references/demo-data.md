# Demo data — what the seed must guarantee

The demo dataset is what evaluators, personas, the e2e suite, the manuals and the video
all stand on. In the first persona round of the gift-card build, four of thirteen
scores were capped by the data, not by the code: expenses without receipts, a shipment
that had never been sent, a failed backup, leftovers from test runs. Treat the seed as
a product with its own acceptance checks.

## The seed obeys the application's own rules
- Create records through the use cases, or, where speed forces direct inserts, through
  the same domain methods and guards. A seed that bypasses a rule produces data the app
  itself would refuse: a sent expense report with no receipts while receipts are
  mandatory, an approval with items still pending.
- Every rule that a parameter switches on (mandatory attachments, two-person
  confirmation, deadlines) has a check in the coverage script that fails the seed when
  the data breaks it. Counting states is not enough; check the invariants too.
- Time-driven states (overdue, expired) are set by running the jobs at the end of the
  seed, never by writing the state directly.
- No failed or broken records unless a journey needs one; then exactly one, named in
  `docs/DEMO.md` with its purpose.

## The seed is reproducible and internally consistent
- Seed with fixed random sequences, so ids, folios and every code derived from them
  (signature hashes, verification codes) come out identical on every rebuild. In the
  gift-card build a hash over random ids changed each reseed, and the compliance matrix
  cited a code that no longer verified. Add a target that seeds twice and compares.
  Dates relative to "today" still move codes that hash dates: cite folios, not codes, in
  documents meant to outlive a rebuild.
- What a record says about itself agrees across its parts: a receipt's shop, items and
  total match the expense it supports, and the shop sells what was bought; every event
  the seed writes for a document carries the document's own date, not seed time. The
  coverage check compares them; an evaluator who reads one receipt will notice.
- Every milestone that issues a document (receipt, certificate, voucher) has it archived
  by the seed; downloads only serve what exists and never generate under the viewer's
  name.
- Two seeded accounts for the same person (one per sign-in method) make every person
  picker ambiguous; show a disambiguator (email) in pickers always.

## Every hand-off can be performed from both sides
For each journey step that passes work from one role to another (ship → receive,
hand over → confirm, submit → review, register → confirm), seed at least one record
waiting at *each* side: one not yet sent (for the sender), one sent and waiting (for
the receiver), one completed (for the history). A persona who only receives must find
something to receive. Check this from the journeys: walk each J-NN as each of its roles
and name the record that role acts on.

## Accounts and leftovers
- Journeys that lock, reset or reconfigure an account (lock-out after failed attempts,
  password recovery, MFA enrolment, disabling) use dedicated seeded accounts, so the
  demo logins keep working for everyone else.
- Agents and personas prefix what they create (`E2E-`, `AUD-`, `MAN-`, `Ronda1`). Run
  the e2e suite against its own database when the stack allows it; otherwise rebuild
  the demo database from empty before anything that will be shown (persona rounds that
  are scored, the video, the hand-over to the user).

## Public reference data
Plausible data makes evaluators trust what they see. Take reference data from official
public sources; keep everything about people and organisations invented.

| Take from public sources | Keep invented |
|---|---|
| Official public holidays for the years the demo spans; they also feed the business-hour calendar of every deadline and SLA | People: names are combinations drawn from public frequency lists, never a real person |
| The national budget classifier (codes and official names) for budget lines | Vulnerable people (children, patients): codes only, never names or ID numbers |
| Territorial codes (regions, provinces, municipalities) | Institutions that serve vulnerable people: invented names |
| Typical consumer prices from official price reports, for amounts and receipt lines | Companies on cards, providers and receipts: realistic kind of business, invented name |
| Formats of official identifiers (purchase-order numbers, tax IDs), with valid check digits | Purchase orders, contracts and any real record: never copied |

- Vendor the data into the repository as small files, with a provenance table (what,
  URL, publisher, date retrieved, terms) in `docs/DATOS_DEMO.md`. Nothing is fetched
  at runtime or in tests.
- Keep the seed deterministic (fixed random seed) and keep stable everything the docs
  and tests cite: demo logins, persona names, unit codes, the folios in `docs/DEMO.md`.
- Check holidays against the deadline rules: if the tender counts business days, a
  calendar without holidays is a defect, not a simplification.
- Do not change seeded amounts to match price data: balances, money identities and the
  folios the docs cite would move. Generate receipt lines that add up exactly to the
  existing amount instead, from a separate random generator so dates and amounts stay
  put.
- Mark every value that has no official series as estimated, row by row, and say so in
  the provenance table; a curated list is fine when the official source is only a
  dashboard.

Sources that worked for a Chilean public-sector build (retrieved December 2026):

| Data | Source | Notes |
|---|---|---|
| Public holidays | gob.cl yearly holiday notes; Diario Oficial for the laws behind moved or regional dates; Dirección del Trabajo for the rules | Next year's list is not published until late in the year: compute it from the laws and mark it |
| Budget classifier, subtítulo 22, and territorial (CUT) codes | DIPRES "Clasificador presupuestario" PDF (SIGFE edition of the year) | Official names and codes; the same PDF carries the CUT annex |
| Region boundary changes | SUBDERE decrees | Example: Ñuble (2018) |
| Food prices | ODEPA open data, consumer prices CSV | CC BY, cite "Fuente: ODEPA" |
| School supplies and uniforms | SERNAC price surveys | Seasonal (February) |
| Public transport fares | DTPM fares page | Exempt from VAT on receipts |
| Purchase-order format | ChileCompra API documentation | Format only; `-SE` and `-AG` suffixes have amount limits |
| Surnames | Registro Civil counts as published in the press | Given names had no downloadable official list |

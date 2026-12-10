# Reading the bases and building the requirements register

The register is the contract for the whole build. Everything later — spec, plan,
briefs, tests, compliance matrix, video — is derived from it, so an item missed here
is an item missing from the offer.

## What a tender document contains

| Part | What it tells you | What to do with it |
|---|---|---|
| Bases administrativas | Deadlines, evaluation criteria and weights, budget ceiling, fines, counterpart duties | With no page range from the user, read the evaluation criteria and the dates; with a range that leaves them out, ask first. The scoring table says which desirable features are worth the most and how much the technical score weighs against price |
| Objetivo / público objetivo | Who uses the system and for what | The product paragraph and the list of roles |
| Requisitos mínimos obligatorios | Pass/fail features; missing one = offer inadmissible | One ID per line, all built, all demonstrable |
| Funcionalidades deseables | Scored extras | One ID per line; do all that are feasible |
| Dimensionamiento / escalabilidad | Users, volumes, growth headroom | Non-functional targets, volume seed, measured performance check |
| Soporte y SLA | Help desk, hours, incident classes, response/solution times, availability, maintenance, backups, end-of-contract data transfer | Software that evidences them (ticketing with SLA timers, availability report, backup/export) plus a list of operational commitments |
| Implementación y capacitación | Go-live steps, deadlines, training hours, manuals | Configuration as data, manuals inside the app, the rest in the commitments list |
| Video demostrativo / acceso demo | The exact functionality list evaluators will check, video length limit, demo conditions | The acceptance checklist, the video shot list, the demo-data requirements |

## Map the whole document first

Run `python3 -I scripts/pdf_pages.py info <pdf>` even when the user gave a page range.
It costs nothing and shows what sits outside the range: tenders usually carry an
annex with the **official compliance table** the bidder must fill ("Tabla de
cumplimiento de requisitos técnicos mínimos y obligatorios", "Requisitos deseables")
and a section with the **scoring criteria**. Both change the work: the compliance
matrix should mirror the annex row by row, and the scoring criteria decide which
desirable features to build first and how much effort they deserve against price.

- **The user named a range that leaves them out:** do not silently read beyond it.
  Name the pages and what is on them ("Anexo 1, pp. 18–20: the official compliance
  table; pp. 6–7: scoring"), say what each would change, and read them once they
  agree. A vague "may I read the rest?" does not let the user decide.
- **The user named no range:** read them. Someone preparing an offer needs the points
  per desirable feature, the weight of the technical score, the budget ceiling and the
  closing date to choose scope; leaving that as an open question returns a
  specification with sixteen desirables and no order. Report dates you computed from
  relative deadlines as computed, to be confirmed on the procurement portal.

## How to extract

1. Read the pages named. Go line by line; lists in these documents are flat and each
   line is a requirement, even two-word ones ("Registro de proveedor.").
2. Give every line an ID that follows the document's own numbering, so an evaluator can
   find it: `3.2-d` for the fourth line under section 3.2, `D-07` for the seventh
   desirable feature, `5.1-c` for a line of the video checklist, `RG-n` for general
   statements that carry a requirement ("operar íntegramente en modalidad web").
3. Keep the original wording verbatim, in the original language, next to the ID.
4. Classify each line: `obligatorio`, `deseable`, `no funcional`, `servicio` (an
   obligation of the provider, not of the software), `evidencia` (video, demo, manuals).
5. Note the tables (incident classes, SLA times, volumes) as data with their exact
   values — they become parameters, seed data and test expectations.

## Judgement calls that come up every time

- **Near-duplicate lines** ("Registro de descripción del gasto" / "Ingresar descripción
  del gasto"): keep both IDs, implement once, map both in the matrix. Dropping one
  looks like a missing requirement to an evaluator ticking a list.
- **Open lists** ("disponible, asignada, rendida, …, entre otros"): implement every
  value named, then add the ones the process needs and say which you added.
- **Vague verbs** ("gestionar", "administrar", "controlar"): spell out the concrete
  actions in the spec (create, edit, change state, list, filter, export, history).
- **Service obligations** (training hours, support schedule, monthly availability
  report): build the software that makes them evidenced when it is cheap (a ticket
  module with SLA clocks, an availability report, manuals in the app) and list every
  one of them in the commitments document either way. Never present a service
  commitment as a software feature that "complies" on its own.
- **Infeasible as written** (a native mobile app, a real integration that needs the
  buyer's credentials): build the closest thing that really works (installable PWA, the
  integration against a local stand-in with the real protocol), mark it as such in the
  matrix, and tell the user.
- **Security and privacy lines** are short and easy to under-build ("Bitácora de
  auditoría", "Bloqueo y desbloqueo de usuarios"). Treat each as a full feature with
  its own screen.
- **The video checklist is the acceptance test.** If a functionality is named there,
  the demo data must make it showable in seconds — plan the seed around it.
- **Volumes come with headroom** ("crecimiento mínimo de 30 %"). The performance check
  runs at the stated volume plus the headroom, not at the demo volume.

## What you produce

- The register, as the feature sections of the spec (one entry per ID, grouped by the
  document's sections) — see [spec-template.md](spec-template.md).
- The skeleton of `docs/TRAZABILIDAD.md` with one row per ID, filled in during
  integration — see [evidence.md](evidence.md).
- A short list of assumptions and of anything that needs the user's decision.
- When the scoring table was read: the desirable features ordered by points, with the
  ones that depend on something external (the buyer's credentials, a store account)
  marked, so the user can see what each decision is worth.

The verbatim text of each requirement lives in the matrix; the spec entry for the same
ID says what to build. Do not copy the literal text into both — it doubles the
length of the document every agent has to read. And mention only documents this stage
produces: a spec that points to a commitments file that does not exist yet sends its
reader looking for it.

Count the IDs per section and compare with the document before moving on. A count that
does not match means a line was skipped.

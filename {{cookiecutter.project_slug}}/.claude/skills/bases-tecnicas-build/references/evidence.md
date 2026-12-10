# The evidence pack

What an evaluation committee actually opens. Each piece must be true of the running
app on the day it is checked.

## 1. Compliance matrix — `docs/TRAZABILIDAD.md`

One row per requirement ID, in the order of the bases:

```markdown
| ID | Tipo | Requisito (texto de las bases) | Pantalla | API | Test | Estado |
|---|---|---|---|---|---|---|
| 3.2-b | obligatorio | Registro masivo mediante carga de archivos Excel y CSV. | /tarjetas/carga-masiva | POST /tarjetas/lotes | tests/e2e/test_tarjetas_carga.py | cumple |
| D-06 | deseable | Aplicación móvil Android/iOS | PWA instalable | — | tests/e2e/test_pwa.py | equivalente |
| 3.11.2-a | servicio | Capacitación de Administradores, mínimo 4 horas | — | — | — | compromiso |
```

`Estado` is one of: `cumple`, `equivalente` (met in a different form — say which),
`parcial`, `pendiente`, `compromiso` (a service obligation, not software). Never write
`cumple` for something you did not see working. Check the file with
`python3 scripts/trace_check.py docs/TRAZABILIDAD.md --spec docs/SPEC.md`.

Cite only evidence a reviewer can verify on the day and that survives a rebuild: a
folio and a screen, not a verification code or a count that moves when the data is
reseeded or the e2e suite runs; name the database a figure comes from (demo or volume).
Check each cited route with the role the row names. Let one persona be a sceptical
evaluator who samples rows weighted to `cumple` and checks each claim in the app; in
the gift-card build that persona found a signature cited from a rejected record, Excel
"formulas" that were fixed values and a role claim that answered "sin acceso".

Where an integration is simulated in the demo (signature provider, identity provider,
mail), every output that names it says so: the signed PDF and the signing dialog carry
"simulated provider (demo)", derived from the adapter configuration.

## 2. Demo access — `docs/DEMO.md`

The bases usually require credentials that work without further action from the
bidder, enough access to verify the minimum requirements, and fictitious or anonymised
data. Provide: the URL; one login per role with what that role can show; the one
command that starts the demo; how to reset the data; a five-minute tour in the order of
the video checklist. Verify every login works on the production build before writing
it down.

## 3. Demo video

- Length under the limit in the bases (or the length the user asks for).
- The shot list is the functionality list of the video section of the bases, in that
  order. Every item named there appears; nothing appears that does not work.
- Record the real app on the production build with the demo data, logged in as the
  role that would do each step. Short on-screen captions name the requirement being
  shown. No slides, no mock-ups.
- If the project has a video skill, use it. Otherwise drive the browser with a script
  (Selenium), capture frames or a screencast at a fixed window size, and assemble with
  `ffmpeg`; keep the script in the repository so the video can be re-recorded after a
  change.
- Check the result: play it or sample frames, confirm the duration and that each shot
  shows the expected screen with data.
- The recording script rots as the app changes: create its setup data with the e2e
  helpers (so a new validation rule reaches both), and run a rehearsal of the video
  (allowing failures) after each fix batch, not only at the end. In the gift-card build
  a card-number rule and a stricter hand-over guard broke 8 of 15 shots at the last
  step.
- Encode the final file for any player: join the clips with one re-encode, not
  `-c copy` (H.264 Main, `yuv420p`, BT.709 primaries/transfer/matrix set with
  `setparams`, `+faststart`). Write it to a temporary name and rename it into place, so
  anyone opening the file during a re-record never gets a half-written one. Test it in
  the player the user named (for example `cvlc` with the `scene` filter). If it shows
  black only with hardware decoding (VLC on NVIDIA/VDPAU), the file is fine: give the
  user `--avcodec-hw=none`.
- Manuals the same way: a check that fails when a generated PDF is older than its
  source, run in the close-out.

## 4. Manuals

User manual and administrator manual, in the language of the bases, readable inside
the app and downloadable as PDF. Organised by task and by role, generated from the
journeys of SPEC §3b with the final labels, messages and real screenshots of the
final app — completed after the features are stable.

## 5. Performance note — `docs/RENDIMIENTO.md`

The stated volumes, the headroom required, the dataset loaded, the key endpoints
measured (p50/p95), the load time of every view against the 500 ms budget (the table
printed by `scripts/view_timing.py`, for two roles) and the result. Numbers come from a run, with the command to repeat
it.

## 6. Commitments that are not software — `docs/COMPROMISOS.md`

Every `servicio` line of the register (support hours, SLA times, training, go-live
deadlines, backups, end-of-contract transfer): the commitment in the tender's words,
what in the product supports it, and what the provider has to do. This keeps service
obligations visible instead of silently "covered" by a screen.

## 7. Verification record

Gates (lint, types, unit tests), the e2e suite result with the number of tests, the
persona scores per round and what moved them, and the list of known gaps. Short, with
the commands to reproduce.

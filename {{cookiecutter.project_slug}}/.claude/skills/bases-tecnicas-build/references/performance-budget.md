# Performance budget

## The budget

| What | Budget | Where it is measured |
|---|---|---|
| **Any frontend view: navigation → usable content** | **< 500 ms**, worst of the measured runs | production build, target data volume loaded, `scripts/view_timing.py` |
| Feedback after a click or keystroke | < 100 ms (state change visible, even if the result takes longer) | by eye and in e2e |
| API endpoint behind a view | p95 < 200 ms at target volume + headroom | the project's perf check |
| Long operations (exports, bulk loads, OCR, backups) | never block a view: run as a job with an explicit state and progress | — |

"Usable" means the main region shows its data, not a spinner. A view that paints a
skeleton in 80 ms and its table in 900 ms is over budget.

The budget holds for **every** view, including the heavy ones (dashboards, reports,
the audit log at full volume) and for every role. It is a gate, like a failing test:
a view over budget is not done.

## The ready marker

The frontend foundation exposes one convention so the budget can be measured the same
way everywhere: the page root carries `data-view-ready="true"` once the main region has
left its loading state (data, empty or no-results — anything but loading or error). The
kit's region wrapper sets it; feature agents do not hand-roll it. Without the marker
the script falls back to Largest Contentful Paint and flags the row.

## Designing for it (decide in the foundation, not at the end)

- **Send the first screen of data with the page.** Server-render the initial list or
  detail (server component / loader) and hydrate; do not ship an empty shell that then
  fetches. One round trip, not a waterfall.
- **Paginate, sort and filter on the server**, with an index behind every filter and
  sort (see [database-design.md](database-design.md)). Page size 25 by default.
- **One request per region.** Compose what a view needs in one endpoint or in parallel
  requests; never a request per row (N+1 from the browser is still N+1).
- **Aggregate ahead of time** for dashboards and reports: summary tables or
  materialised views refreshed by a job, not `GROUP BY` over the whole history per visit.
- **Cache what rarely changes**: catalogs, permissions, the state map. Invalidate on
  write.
- **Keep the bundle light**: no heavy client library for something the kit already
  does; lazy-load charts, previews and editors; images sized and compressed.
- **Keep previous data while refetching** (filter or page change) so the view never
  goes blank; show the loading state inside the region.
- **Count what you measure against**: test at the stated volumes plus headroom, as the
  least privileged and the most privileged role (scope filters change the query plan).

## Measuring and gating

```bash
python3 scripts/view_timing.py --base http://localhost:<port> \
  --routes-file docs/views.txt --budget 500 --runs 5 \
  --login-path /login --user <demo user> --password <demo password>
```

- Run it on the production build with the volume dataset loaded. One browser session at
  a time.
- `docs/views.txt` lists every route of the screen map (detail routes with a real id).
- Each feature agent runs it on its own views before reporting; integration runs it on
  all of them, as two roles, and writes the table into the performance note.
- A view over budget goes back with the numbers. Find the cause before changing code:
  TTFB high → the endpoint or its query (`EXPLAIN (ANALYZE, BUFFERS)`); TTFB low but
  view slow → client waterfall, bundle or render cost.
- When an optimization is needed, try two approaches and keep the numbers of both.
- Numbers taken on the dev server are not evidence: agents will report them as if they
  were. Ask for production-build numbers by name.
- Detail routes in `docs/views.txt` carry ids from one database; regenerate the list for
  the volume database before measuring there.

## Load
A requirement such as "supports 500 users" needs a concurrent run, not single-user
latency: logged-in sessions across several roles doing a realistic mix of lists,
details and searches against the volume data, reporting p50/p95, error rate and
throughput (`make perf-check`). One Python API process saturates its core well before
500 users — plan for at least two workers or replicas, and state the measurement's
limits (one host, no network latency, reads only) in the performance note.

A list endpoint that joins its labels before paginating slows down with the table, not
the page: select the page of ids from the base table first, then join only those rows.

# Code organization: what, why and how

## What changed

The application still uses Next.js for the browser interface, FastAPI for the HTTP API, PostgreSQL for saved data, and Playwright plus axe-core for scanning. The refactor keeps these technologies and their existing conventions. It groups code by the job it performs.

For example, changing how a screenshot is stored now starts in one screenshot module. It no longer requires searching through the crawl loop, HTML parser and browser setup in one large file.

## Why this structure fits the project

The project already separates routes, services, repositories, models and schemas. A **route** receives an HTTP request. A **service** performs an application task. A **repository** reads or writes database records. A **model** describes a stored database record. A **schema** describes accepted input or returned output.

We keep those boundaries rather than introducing a second set of domain classes, interfaces and adapters. This is a practical use of separation of responsibilities. It is not a claim that the application implements every rule of strict Clean Architecture: services and repositories still use the existing SQLAlchemy and framework conventions where they already did.

The [Clean Architecture article supplied with the request](https://medium.com/@rudrakshnanavaty/clean-architecture-7c1b3b4cb181) explains responsibilities and dependency direction, and recommends adapting the layers to the application. The implementation also follows [FastAPI's router guidance](https://fastapi.tiangolo.com/tutorial/bigger-applications/) and [Next.js project organization conventions](https://nextjs.org/docs/app/getting-started/project-structure).

## How to find backend code

All paths in the tables are relative to the repository root.

| Location | What belongs here | Example |
| --- | --- | --- |
| `backend/app/main.py` | Create the app, register routers, install CORS middleware | The existing `uvicorn app.main:app` command still works |
| `backend/app/config.py` | Application settings read from the process environment | Allowed browser origins and scan execution mode |
| `backend/app/api/` | HTTP endpoints grouped by feature | `scans.py` owns scan creation and history URLs |
| `backend/app/api/dependencies.py` | Shared HTTP checks | Extract a bearer token, find its user, enforce request limits |
| `backend/app/schemas/` | Request validation and response shapes | `ScanPageRequest` and `SavedScanResponse` |
| `backend/app/services/` | Scanning, auth operations, repair generation, metrics | `repair_suggestion_service.py` calls the AI provider |
| `backend/app/repositories/` | Queries and database changes | Save a scan or load only the current user's history |
| `backend/app/models/` | SQLAlchemy database records | `ScanRun` and `UserSession` |
| `backend/app/utils/` | Small supporting operations | URL validation, stored-key encryption and persisted URL identity |
| `backend/app/scan_worker.py` | Claim queued work, reuse a browser and execute jobs | Process the next waiting scan |
| `backend/alembic/versions/` | Database schema migrations | Add or change a stored column |
| `backend/tests/` | Backend behavior and regression checks | User isolation, lightweight polling, cancellation and scanner fallback |

### Endpoint ownership

The router filenames are the starting point for finding an endpoint. Registering a router does not change its public URL.

| Router | Existing URLs |
| --- | --- |
| `api/auth.py` | `/auth/signup`, `/auth/verify-email`, `/auth/login`, `/auth/me`, `/auth/logout`, `/auth/google`, `/auth/forgot-password`, `/auth/reset-password` |
| `api/scans.py` | `/scan/page`, `/scans`, `/scans/{scan_id}`, `/scans/{scan_id}/cancel`, `/scans/{scan_id}/queue/remove`, `/scans/{scan_id}/queue/prioritize` |
| `api/repairs.py` | `/scans/{scan_id}/repair-suggestion-groups`, its `/{group_key}/generate` endpoint, and `/scans/{scan_id}/repair-suggestion-bundle` |
| `api/preferences.py` | `/preferences`, `/preferences/reset` |
| `api/system.py` | `/`, `/health`, `/metrics`, `/test/page-bad`, `/test/page-js-rendered` |
| `api/mcp.py` | Internal `/mcp/link`, `/mcp/identity`, `/mcp/scans` and scan detail/issue endpoints |

The public MCP protocol endpoint remains in the Next.js app at `/api/mcp`. The backend MCP router is its internal bridge. Their different token checks remain separate.

### Scanner ownership

Call `scan_page` in `services/page_scanner.py` to run a scan. That file owns single-page versus multi-page execution, crawl progress and cancellation between pages. The focused modules below do the individual jobs.

| Module under `backend/app/services/scanning/` | Responsibility |
| --- | --- |
| `types.py` | Scan options, parsed page data, results, exceptions and queue callback data |
| `settings.py` | Existing render waits, screenshot cap and scan time budget |
| `html_checks.py` | Parse HTML, build source hints and DOM paths, run custom accessibility checks |
| `browser.py` | Start/close browser sessions, inspect rendered pages, run the raw-HTML fallback |
| `screenshots.py` | Capture element context, deduplicate images, store/upload screenshots |
| `crawl_urls.py` | Discover and normalize links, filter file types/patterns, check robots policy |
| `timing.py` | Record time spent in scanner phases |

The scanner's data classes and established helper imports remain available through `services/page_scanner.py`. New internal work should use the owning module. A test that replaces a function must replace the name in the module that calls it. For example, screenshot storage tests patch `scanning.screenshots._upload_screenshot_to_cloudinary`.

`services/scan_jobs.py` owns in-process background jobs and the shared database queue callbacks. Both the background execution path and the standalone worker use those callbacks. They publish progress and read queue changes/cancellation in the same way.

### Persistence ownership

| Repository | Responsibility |
| --- | --- |
| `scan_repository.py` | Create/claim jobs, recover stale work, retry, complete, fail and cancel scans |
| `scan_history_repository.py` | Load/list/delete a user's saved scans, map records to API responses, read crawl memory |
| `scan_queue_repository.py` | Publish progress and apply queue removal/prioritization |
| `scan_issue_repository.py` | Build issue rows, append newly found issues, replace final issues and discard retry data |

The original `scan_repository` imports remain available to existing callers. This keeps worker, API and benchmark imports working while the actual implementations have clear owners. The refactor does not move transaction boundaries: functions that committed before still commit, and issue helpers that depended on their caller's transaction still do.

For example, progress updates append only new issue rows. Completion still replaces them with the final authoritative result. Lightweight history polling still avoids loading the issue collection.

## How to find frontend code

| Location | What belongs here |
| --- | --- |
| `frontend/src/app/` | Next.js pages, layouts and server route handlers; route groups such as `(auth)` and `(dashboard)` keep their existing URLs |
| `frontend/src/components/<feature>/` | Visible parts of each feature, such as issue rows and report tabs |
| `frontend/src/components/ui/` | Existing shared UI controls |
| `frontend/src/hooks/` | React state, effects and user actions shared with pages |
| `frontend/src/lib/` | API helpers, data mapping, authentication and supporting logic |
| `frontend/src/lib/contexts/` | Shared auth and preferences state |
| `frontend/src/lib/mcp/` | Public MCP protocol, OAuth checks and backend bridge helpers |
| `frontend/src/test/` | Test setup and reusable fixtures |
| `frontend/e2e/` | Browser tests with mocked backend requests |

### Saved scans and reports

Existing callers can still import from `@/lib/saved-scans`. That import now resolves to a directory with focused files:

| File under `frontend/src/lib/saved-scans/` | Responsibility |
| --- | --- |
| `index.ts` | Keep the existing public import names available |
| `types.ts` | Saved scan, issue, report and repair response types |
| `api.ts` | Authenticated scan/history/queue/cancel/repair HTTP calls and their existing errors |
| `issues.ts` | Convert saved findings into issue rows and build location/WCAG/category display text |
| `reports.ts` | Convert saved data into report metadata, severity/page/category/principle groups |

Internal modules import their dependencies directly instead of importing their own public entry point. This avoids a circular dependency: a situation where module A needs B while B needs A before either has finished loading.

### Scan and Issues state

- `hooks/useDashboardScan.ts` coordinates scan requests, results, queue actions and notifications for the dashboard.
- `lib/scan-polling.ts` waits for saved scan updates, chooses lightweight versus full reads, handles terminal states and maps a saved result to the dashboard shape.
- `hooks/useScanProgress.ts` owns the existing estimated progress interval and its cleanup. That percentage is still an estimate, rather than a measurement of backend completion.
- `hooks/useSavedScanIssues.ts` owns Issues page loading, filtering, counts and selection. `app/(dashboard)/issues/page.tsx` keeps the visible layout and navigation.

These are code moves. The known older-scan selection limit, report WCAG label and other findings in the [existing audit](../audits/code-quality-report.md) are not fixed by moving them.

## How a real scan moves through the application

```mermaid
flowchart TD
    Page[Dashboard page and components] --> Hook[useDashboardScan]
    Hook --> Route[api/scans.py]
    Route --> Settings[scan_options_resolver.py]
    Route --> Jobs[scan_repository.py]
    Jobs --> DB[(PostgreSQL)]
    Worker[scan_worker.py or scan_jobs.py] --> Jobs
    Worker --> Scanner[page_scanner.py]
    Scanner --> Internals[services/scanning modules]
    Worker --> Queue[scan_queue_repository.py]
    Queue --> Issues[scan_issue_repository.py]
    Queue --> DB
    Hook --> Poll[scan-polling.ts]
    Poll --> History[History endpoint and scan_history_repository.py]
    History --> DB
    Poll --> Hook
```

**What:** The diagram shows the same scan feature from the browser to storage and back. Each arrow means one part calls another.

**Why:** The page should not need to know how Chromium starts or which database query stores an issue. Each part can focus on its own job.

**How, step by step:**

1. A signed-in user submits `https://example.com`. The dashboard hook sends the URL and existing scan options.
2. The scan router checks the session and request limit. The settings resolver combines explicit request values with saved preferences.
3. In worker mode, the job repository saves a waiting scan and the API returns its ID. In background mode, the existing execution choice still applies.
4. The worker claims the job and calls `scan_page`. Browser, HTML and screenshot modules perform their parts of the scan.
5. Queue callbacks save progress. Issue persistence appends new findings; completion saves the final result.
6. The frontend polls for status. It requests full issues when needed and once a terminal state is reached, then updates the dashboard.

For a saved report, the shorter route is: report page → saved-scan API helper → history router/repository → report mapper → report components.

## How to extend the project

1. Find the existing feature owner using the tables above. Reuse its current patterns before adding a module.
2. For a new API field, update the request/response schema, owning route, required service/repository, frontend type and affected tests together.
3. For a new custom accessibility check, start in `scanning/html_checks.py`; for axe configuration, use `services/axe_scanner.py` and the options resolver.
4. For a database change, update the model and add an Alembic migration. This refactor itself needs no migration.
5. For visible UI, keep the Next.js route and client/server boundary correct, reuse feature/UI components and preserve keyboard/screen-reader behavior.
6. Run the relevant tests after each meaningful change. Test error and cancellation paths as well as the successful case.
7. Update this map and the linked feature documentation when ownership or behavior changes.

Do not split a file just because it reaches a particular line count. The repair service, report AI tab, auth configuration and other existing modules already group related work. Keeping related logic together makes them easier to understand than adding one file for every function.

## Verification record

See the dated entry in [the refactoring changelog](../audits/refactoring-changelog.md) for checks actually run and their limits. Passing local tests does not establish production OAuth configuration, live PostgreSQL concurrency behavior or successful external AI/Cloudinary calls.

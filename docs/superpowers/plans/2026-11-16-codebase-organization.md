# Codebase Organization Implementation Plan

> **For agentic workers:** Use native execution in this session, one verified module at a time.

**Goal:** Make existing functionality easy to locate without changing application behavior.

**Architecture:** Keep FastAPI routers, services, repositories, models and schemas, and Next.js App Router routes, feature components, hooks and libraries. Extract actual responsibilities from the large modules; keep useful existing entry points and public imports.

**Tech Stack:** Python, FastAPI, SQLAlchemy, Pydantic, Next.js 15, React 19, TypeScript, Tailwind, pytest, Vitest and Playwright.

**Spec:** The user's supplied “Refactor and Organize the Entire Codebase” request, dated 16 November 2026.

## Global constraints

- Preserve API paths, operation IDs, schemas, validation, authentication, authorization, errors, transactions and scan behavior.
- Preserve UI markup, styling, animations and interactions.
- No new dependencies, database migrations, configuration requirements or production changes.
- Do not open environment files. Run verification with synthetic settings and environment-file loading disabled where supported.
- Inspect callers, test patches, fixtures, scripts and documentation when moving a symbol.

## Review focus

- Authentication failures and rate-limit responses must retain their status codes and messages.
- Scan cancellation must retain partial results; queue edits and worker recovery must retain their transactions.
- Lightweight polling must avoid loading issue rows and must still fetch full terminal results.
- Rendered scanning and raw-HTML fallback must preserve their cleanup and error handling.
- Reports, issue locations, screenshots and public imports must keep the same values.

## Task 1: Establish the baseline

- [x] Inventory tracked source, manifests, runtime entry points, oversized modules and existing conventions.
- [x] Record the existing OpenAPI document and source declarations for comparison after moves.
- [x] Run pytest and Vitest before editing; record failures or unavailable checks separately.

## Task 2: Backend API ownership

- [x] Create `backend/app/api/` routers for auth, scan execution/history/queue, repairs, preferences and system/demo endpoints. Keep `main.py` responsible for app composition and CORS.
- [x] Move shared bearer authentication and HTTP rate-limit helpers to `api/dependencies.py`; move CORS and execution-mode settings to `app/config.py`.
- [x] Move background execution and queue-control construction out of `main.py` into `services/scan_jobs.py`.
- [x] Update every test patch and helper import to its actual owning module; preserve endpoint signatures and compare OpenAPI.
- [x] Run API, auth, preference, cancellation and performance tests.

## Task 3: Scanner responsibilities

- [x] Keep `services/page_scanner.py` as scan orchestration. Extract scan data classes, HTML parsing/custom checks, browser analysis, screenshots, crawl URL policy and phase timing into focused modules under `services/scanning/`.
- [x] Keep the existing `scan_page`, `ScanOptions`, exceptions and browser session imports available. Rewire tests and benchmark patches to the correct owner.
- [x] Run scanner, performance, cancellation and worker tests after extraction.

## Task 4: Persistence responsibilities

- [x] Separate history queries/response mapping, issue-row persistence and queue operations from scan-job lifecycle code under `repositories/`.
- [x] Reuse unchanged normalization helpers and preserve public imports where callers already depend on them.
- [x] Run repository, API, polling and cancellation regression tests; inspect commit/rollback ownership.

## Task 5: Frontend responsibilities

- [x] Organize saved scan types, API calls, issue mapping and report mapping under `lib/saved-scans/`; preserve the existing import entry point.
- [x] Extract polling and response mapping from `useDashboardScan` into a scan library module; keep React UI state in the hook.
- [x] Move the Issues route's state and filtering into a dedicated hook, retaining its markup and effect behavior.
- [x] Run all Vitest tests, TypeScript checks and a production build with environment-file reads disabled. Attempt browser verification only without reading environment files.

## Task 6: Developer navigation and final verification

- [x] Add a what/why/how architecture guide with folder ownership, endpoint locations, request examples and rules for adding features.
- [x] Update README, system architecture, affected module guides, inventories and tracking records to point to current owners.
- [x] Check moved declarations, references, local import cycles, documentation links and whitespace.
- [x] Report exact check results, baseline failures, remaining verification limits and any structural work left open.

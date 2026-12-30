# Refactoring decisions

## 16 November 2026: organize existing responsibilities

**What changed:**

- `main.py` now assembles FastAPI routers and middleware. Routes live in `app/api/`, shared HTTP checks in `api/dependencies.py`, application settings in `config.py`, and in-process background jobs in `services/scan_jobs.py`. The MCP bridge moved into the same API folder.
- `page_scanner.py` coordinates scanning; `services/scanning/` owns types, settings, HTML checks, browser work, screenshots, crawl URL policy and timing.
- `scan_repository.py` owns job lifecycle, with focused history, queue and issue repositories. Established imports remain available. Worker and in-process scans share queue callbacks.
- `lib/saved-scans/` separates types, HTTP calls, issue mapping and report mapping while preserving `@/lib/saved-scans` imports. Polling, estimated progress and Issues state have their own modules. UI markup and interactions remain unchanged.
- Updated test patches, benchmark instrumentation, source links, inventories and beginner documentation. The [code organization guide](../architecture/code-organization.md) explains what each folder does, why it exists and how a request moves through it.

**Why:** Separate real responsibilities without replacing the existing framework structure or adding dependencies, generic repository interfaces, new configuration, schema migrations or behavior changes. Existing focused modules remain together; line count alone is not a reason to fragment them.

**How verified:**

| Check | Result |
| --- | --- |
| Full backend pytest suite | 234 passed |
| Full frontend Vitest suite | 132 passed across 23 files |
| TypeScript without incremental cache | Passed |
| Production Next.js build | Passed, including built-in lint/type checks |
| Chromium E2E against production build | 16 passed; backend calls mocked |
| Real local scanner fixtures | Rendered JavaScript: 8 issues; forced fallback: 22 issues with axe/screenshots; rendered crawl: 5 pages, 9 issues |
| Benchmark instrumentation smoke check | Extracted render/parse/screenshot hooks recorded calls |
| Entire OpenAPI document comparison | Identical across 27 documented paths |
| Moved Python syntax-tree comparison | 137 functions/classes unchanged, except `app` → `router` in decorators |
| Backend local import graph | 52 modules, no cycles |
| Frontend runtime import graph | 121 source files, no cycles |
| Local documentation targets and whitespace | 1,407 targets resolved; whitespace check passed |
| Independent source review | No actionable regression found |

The checksum test for vendored axe now compares normalized LF text so a Windows CRLF checkout does not fail the recorded content hash. The vendored file and expected hash are unchanged. Local test networking initially caused API tests to stall and 25 MCP frontend tests to fail; both suites passed once their own local servers were reachable. No application workaround was added.

Build and E2E used synthetic settings and a temporary harness that intercepted environment-file reads before file contents were opened. Vitest used `envDir: false`. Temporary movers, snapshots and verification harnesses were removed after use. No environment files were opened.

**Limits:** This establishes local regression coverage and source equivalence, not a live production integration result. PostgreSQL concurrency, deployed workers, migrations, production OAuth, real AI and Cloudinary remain unverified. The [existing audit findings](code-quality-report.md) remain open because fixing them would change behavior. No commit, push or deployment is included.

## 6 November 2026: initial discovery and documentation

**What changed:** Added a module inventory, coverage tracker, audit and developer-facing guides. Existing project changes in the working tree predate this documentation effort and are not attributed to it.

**Why:** Give a new developer a map of the implementation and record important risks without confusing observations with fixes.

**Production refactoring:** None in this initial pass. The highest-impact candidates involve security, worker ownership, authentication or externally visible behavior. They require focused characterization, design and verification before changes can be called behavior-preserving. See the [audit](code-quality-report.md).

**Verification:** Refer to the current [progress tracker](../PROGRESS.md); no live deployment, migration or external service is implied by a documentation change.

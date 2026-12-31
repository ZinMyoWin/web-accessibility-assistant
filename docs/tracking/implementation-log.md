# Implementation Log

## 2026-12-31 - Account emails: three fixes after the review

- **A failed reset email costs nothing.** Before, the new link was saved and older links were ended before the email was sent. After four failed emails nothing was sent anymore, and the link that did arrive was dead. Now a link whose email failed is deleted, and older links end only after a new email was sent.
- **The limit of 5 reset emails also holds for requests at the same moment.** Before, 20 requests at once could send more than 5 emails, because they all counted before any of them had saved its link. Now they count one after the other (a lock on the user's row).
- **"Forgot password?" is honest.** When the email settings are missing, it answers 503 "We cannot send emails right now" for every address. Before, it said that a link was sent.
- **Sign-up counts per visitor again.** Sign-up, "Forgot password?" and "choose a new password" now go through the website server (`/api/account/...`), like login. It tells the API who the visitor is, so one person cannot use up the limit of everybody. This works on Vercel, with the same `OAUTH_PROXY_SECRET` on both sides. Elsewhere, such as in Docker, all visitors share one limit.

There is no new setting and no new migration. The [account email guide](../guides/account-emails.md) explains the details.

## 2026-12-30 - Account emails and confirmed addresses

This solves the two email problems that the audit left open. The full story, with examples and setup steps, is in the [account email guide](../guides/account-emails.md).

- **Reset links are emailed.** Before, the link was created but nobody received it.
- **New accounts confirm their address.** Sign-up sends a link. The page behind it also asks for the password, so an accidental click cannot confirm a stranger's account.
- **Old accounts confirm at their next password login.** Nothing is deleted.
- **Google sign-in is safe.** On an unconfirmed account, the Google user keeps the scans, and every way back in for the person who made it is removed.
- **Safe local mode.** `EMAIL_DELIVERY=log` prints the email and sends nothing. On a hosting service this mode is refused, because working links would end up in the log.

New settings: `EMAIL_DELIVERY`, `BREVO_API_KEY`, `EMAIL_FROM_ADDRESS`, `EMAIL_FROM_NAME`. `PASSWORD_RESET_LOG_LINKS` is removed; use `EMAIL_DELIVERY=log`. New migration: `9848b576f077`. Set the email settings **before** you deploy, because sign-up stops without them.

## 2026-12-30 - Full project audit and fixes

The whole project was checked, and every problem was written down in the [audit report](../audits/2026-12-30-full-project-audit.md) with its cause, its fix and the results. In short:

- **Scans are faster.** The scanner now waits only until a page is quiet, and it loads the next page while it checks the current one. A single-page scan of the test website went from 5.2 s to 1.4 s, and a 5-page scan from 13.0 s to 5.9 s. The worker opens its browser before the first scan arrives.
- **Screenshots show only the element.** A small button gives a small picture of that button. Multi-page scans have these pictures too.
- **More correct results.** Links without text and pages with web components are now reported correctly.
- **MCP is reliable.** A short problem at the login provider, a sleeping API or clocks that differ a little no longer end the connection. One tool call counts once towards the limit.
- **Safer.** A password reset ends all sessions, login limits count each visitor on Vercel, login links cannot lead to another website, and missing secrets are reported in the log.
- **Preferences are honest.** Options that do nothing yet are marked "Coming soon". A loading error can no longer replace your settings with default values.

New settings: `SCAN_PAGE_CONCURRENCY` and `SCAN_RENDER_QUIET_MS`. Changed defaults: `SCAN_MAX_SCREENSHOTS` is 20 and `SCAN_RENDER_SETTLE_MS` is 0. `ENCRYPTION_KEY` and `SCAN_ALLOW_PRIVATE_TARGETS` now reach the containers in both Compose files. There is no new database migration.

## 2026-12-05 - Smaller issue screenshot crops

Issue screenshots now use a crop of at most 800 × 450 pixels around the visible part of the issue's element. If the element cannot be captured, the scanner uses a centered crop of the viewport. The browser still renders at its original viewport size for accessibility checks.

Two runs per configuration used the live BBC Technology page, a fresh test database, and the same 512 MiB container limit. The peaks include the worker and Chromium.

| Configuration | Peak total memory | Saved results per run |
| --- | ---: | --- |
| Previous crop, screenshots on | 484.2–486.0 MiB | 58 findings and two distinct images |
| Smaller crop, screenshots on | 456.0–467.3 MiB | 58 findings and two distinct images |
| Smaller crop, screenshots off | 415.4–421.2 MiB | 58 findings and zero images |

The test reopened the database and decoded the saved JPEGs. It used inline image storage in isolation. Actual peaks can vary with the page and its resources.

## 2026-12-05 - BBC Technology browser memory

The BBC Technology single-page scan restarted the 512 MiB Render worker before it saved a page. In a local container using the worker image and public page assets, the original scan hit the memory limit during axe-core analysis with screenshots both enabled and disabled. Chromium was already carrying most of the memory after the page rendered and its advertising and analytics scripts had loaded. A 768 MiB baseline with screenshots disabled still reached 699.7 MiB.

The shared browser context now skips a fixed set of background advertising and analytics requests. Direct visits to those sites continue normally. The filter leaves page content, styles, images, consent and subscription services available. Findings describe the page that the filtered browser rendered.

| BBC Technology test (512 MiB cap) | Outcome |
| --- | --- |
| Before, screenshots enabled | Out-of-memory kill during axe-core, before capture |
| Before, screenshots disabled | Out-of-memory kill during axe-core |
| After, screenshots enabled | 457.8–462.0 MiB peak, two successful runs with two saved images each |
| After, screenshots disabled | 407.3–409.2 MiB peak, two successful runs |
| After, Chromium reused for both modes | Both runs completed, with a shared peak of 453.1 MiB |

The capped runs used the live BBC page with public assets and an isolated database. Peak memory may vary as the page and its resources change.

## 2026-12-05 - Worker memory and interrupted scans

### What changed

- The scanner requests full axe-core details for violations. The dashboard and scan history show when a worker is active, a scan is waiting to retry, a retry is active, or all attempts have failed.
- The scan API can recover an expired worker claim during status reads. A live worker refreshes its claim during slow page analysis, and renewals pause if the worker stays quiet past its renewal window.
- A retry updates findings for each page it finishes revisiting and keeps saved findings for untouched pages. Once the server accepts a cancellation request, the dashboard keeps showing it through any delayed status response.

### Why

The worker was killed on a single-page scan before it could save the page. The dashboard kept showing “Running” when it could only see the expired worker's last saved status. Retrying also used to delete findings from previously saved pages.

### How it was verified

The existing local worker image ran one synthetic page with 2,500 labeled fields and 12 failing buttons, an in-memory database, and a 512 MiB container cap. The container had no external network. Memory readings included the worker, Chromium, and the rest of the container.

| Version | Screenshots | Peak memory | Outcome |
| --- | --- | --- | --- |
| Original | Default | 512.0 MiB | Out-of-memory kill during axe-core, before the page was saved |
| Original | Off | 512.0 MiB | Out-of-memory kill in the paired run. An earlier run completed at 414.5 MiB. |
| Fixed | Default | 432.8 and 435.7 MiB | Both runs saved one page, 12 findings, and nine distinct screenshots |
| Fixed | Off | 380.8 MiB | Saved the same 12 findings |

A separate local PostgreSQL exercise killed three real worker processes and verified that polling requeues an expired attempt, that a new worker can claim it, and that the last interruption is saved as a failure with the first attempt's findings still present. Backend and frontend regressions cover those transitions and cancellation. The measurements apply to the local fixture. Production behavior remains unverified.

The follow-up regression tests hold a worker inside a slow page until its heartbeat renews, cancel a retry after it replaces one page's findings, and deliver an older poll after cancellation is accepted. A separate dashboard test checks that replacement findings arrive even when the total stays the same.

The slow-worker and cancelled-retry checks also passed against isolated PostgreSQL. A fresh pair of runs of the dense page under the 512 MiB cap completed with the same 12 findings. Both runs reached the cap without an out-of-memory kill, so the earlier peak readings should not be treated as guaranteed headroom.

## 2026-12-04 - Saved scans and local MCP verification

Reports use the recorded scan state, scanned pages and saved WCAG setting. Legacy scans without a recorded setting display "Not recorded". The Issues page opens a linked scan outside the most recent 50 and can sort individual findings by the number of distinct pages with the same rule. Focused tests cover the report mapper, issue hook and scan repository.

An official MCP client initialized against the local Next.js route, listed the three tools and called each against FastAPI with a synthetic SQLite scan. The same endpoint returned 401 with no token and 403 for an unlinked test identity.

## Documentation Rule

Update this file every time a meaningful feature or milestone is completed.

For each update, record:

1. what was implemented
2. why it was implemented
3. which files were created or changed
4. how it was verified
5. what the next step is

This document is meant to support:

- progress tracking
- final report writing
- testing evidence
- supervisor updates

## 2026-12-05 - Hosted MCP rollout and Auth0 account linking

Preferences now checks the saved Auth0 link for the signed-in account and
configured issuer. The button stays disabled after linking, including on refresh,
and the Auth0 start and callback check for an existing link before continuing.

- Added a Preferences entry point that binds the Auth0 authorization attempt to
  the signed-in AccessAudit session and reuses the existing MCP link checks.
- Deployed commit `b7163850b7f7104d03129fb0cfaf6c90e4822464` to Vercel. Codex
  reported 154 frontend tests and TypeScript passing before the push.
- Restored public discovery by removing the malformed origins override and
  redeploying Vercel. Aligned the bridge settings on both services, then granted
  the separate Auth0 linking application user-delegated `scans:read`.
- Render recorded the successful production link (`POST /mcp/link` 200 at
  13:24:58 UTC). ChatGPT returned one saved scan, with Render recording
  `GET /mcp/identity` and `GET /mcp/scans` 200 at 13:26:37 UTC. The live check
  covered this single ChatGPT scan-list request.
- See the [MCP production runbook](../guides/mcp-production-runbook.md#december-5-rollout-and-validation)
  for setup, troubleshooting, and the retest procedure.

## 2026-11-04 - Authenticated Remote MCP Integration

### What

Added a stateless Streamable HTTP MCP endpoint in the existing Next.js Node
deployment using official stable SDK v2.4.0, with current 2026-07-28 protocol and
2025-era compatibility. Three read tools list scans, read summaries, and page
through issues; a static resource explains usage and a prompt guides scan reviews.
Strict schemas and SQL projections exclude screenshots, account settings, secrets,
worker diagnostics, and unbounded issue collections.

External OAuth JWTs require asymmetric JWKS verification, exact issuer/resource
audience, expiry, stable subject, and `scans:read`. Account linking proves both an
existing application session and the OAuth identity; unlinking immediately removes
bindings. A dedicated internal assertion expires within 60 seconds, and FastAPI
resolves the persisted binding and enforces scan ownership on each call. Migration
`9848b576f076` adds identity links and shared atomic per-user request counters.

Added configuration examples, Compose wiring, and the detailed
[integration guide](../guides/mcp-integration.md). Applied compatible dependency
security updates, including Next.js 15.5.28 and PostCSS 8.5.32; a narrow Next.js
PostCSS override resolves its formerly pinned older copy. No forced major upgrade
of the existing test framework was performed.

### Why

External assistants need delegated, scoped access to existing users' saved scans.
The existing NextAuth login is an OAuth client, so a real external authorization
server supplies consent, PKCE, registration and issuance. Keeping transport inside
Next.js avoids another deployment while FastAPI remains the ownership boundary.
Explicit links prevent email-based account guessing and shared counters preserve
limits when API processes scale.

### Files

Frontend MCP route, metadata routes, linking route, and `src/lib/mcp/`; backend
MCP router, authentication helper, repository projections, models and migration;
MCP tests and the existing migration-head assertion; package manifests/lock;
environment examples, both Compose files, README, architecture, feature checklist,
documentation index, and the integration guide. Existing local secret files were
not modified.

### How verified

- Backend: all 234 tests passed, including 33 new MCP cases; compilation passed.
- Frontend: all 129 tests across 22 files passed, including 74 MCP cases;
  TypeScript and production build passed.
- Existing Chromium browser regression suite: all 16 tests passed against a
  temporary production server, including sign-in, dashboard, scan cancellation,
  responsive pages, keyboard dismissal/focus return, and report printing.
- Official SDK clients exercised current and legacy discovery, tool calls,
  resources and prompts with real ES256/JWKS fixtures. Backend tests exercised
  real persisted app sessions, cross-user isolation, linking conflicts/revocation,
  SQL paging/projections, and concurrent atomic rate accounting.
- Independent review reproduced and fixed a reverse-proxy authority bug. A running
  production Next.js server verified metadata HTTP 200, a canonical public Host
  reaching the OAuth HTTP 401 challenge, and a foreign Host receiving HTTP 403.
- The new migration's upgrade/downgrade/upgrade cycle passed on disposable SQLite
  established at the preceding revision; the historical chain uses PostgreSQL
  JSONB and was not initialized from zero on SQLite. No real database was changed.
- Both Compose configurations validated with example environment values;
  `git diff --check` passed. Local dependency inspection confirms Next.js resolves
  PostCSS 8.5.32 consistently.

### Remaining deployment prerequisites and limits

Configure an OAuth provider, link actual users, migrate the intended PostgreSQL
database, install HTTPS ingress and unauthenticated traffic controls, and verify
real ChatGPT/Claude OAuth connections before public release. Provider JWT
revocation normally waits for token expiry; unlinking provides immediate app-side
revocation. No write tools or provider-specific onboarding wizard are included.
Known development-only Vitest dependency advisories remain; a forced test-framework
major upgrade is outside this change. The final dependency audit was not resubmitted
after the PostCSS override; local resolution and build/tests were verified.

## 2026-11-03 - Complete AccessAudit Interface Redesign

### What

Redesigned all 12 public/account/workspace routes using a shared semantic palette,
Manrope typography, accessible control foundations and responsive page layouts.
The public home/about pages now use a product-led finding/repair preview and open
editorial layouts. Canonical auth pages and `/signup` share AuthShell and the same
MarketingLogo as the workspace.

Workspace navigation and mobile issue inspection now use Radix dialogs with
Escape, focus containment and return. History rows provide real links and compare
checkboxes. Reports use responsive natural flow and keep page findings in print.
Preferences have associated labels, selected-state announcements and readable
descriptions. Nonfunctional placeholder actions and the local-only WCAG-display
toggle were removed. No backend, auth, scan hook, API mapping or dependency changes.

### Why

The old interface combined dense small type, low-contrast descriptions, repeated
gradient/card treatments and inconsistent auth layouts. Mobile issue details were
unavailable; history rows required a pointer; the mobile sidebar lacked keyboard
focus management. The redesign addresses those usability issues while retaining
working scan, queue, report, AI guidance, export and preference-save behavior.

### Files

- `frontend/src/app/globals.css` and root/route-group layouts
- Public, auth, dashboard, home, issues, history, report, preference and UI components
- Auth/navigation/disclosure/history/provider component regression tests
- `frontend/e2e/redesign.spec.ts`
- `docs/design/2026-11-03-accessaudit-redesign.md`, README, architecture and checklist

### How verified

- `npm run build`: passed; all routes compiled and generated.
- `npx.cmd tsc --noEmit --incremental false`: passed.
- `npm test`: 17 files / 55 tests passed.
- Complete Playwright suite on production preview: 16 tests passed.
- All 12 routes checked at 320, 375, 768, 1024 and 1440px: no horizontal overflow;
  no automated WCAG A/AA violations from the vendored axe engine.
- Desktop/mobile/tablet, inspector and print screenshots reviewed; generated
  evidence retained locally in ignored `output/playwright/`.
- Subagent source/accessibility review; action, muted-copy, control-boundary and
  score-text contrast corrections integrated.

### Remaining verification limits

Real provider-backed scans, external Google OAuth and backend persistence were
not re-run; browser tests use deterministic API fixtures. Manual screen-reader
and real-device cross-browser testing remain separate. Existing legal placeholder
links and globally unapplied theme/high-contrast/density preferences remain.

## 2026-06-18 - Junior Developer Documentation Refresh

### Completed work

- rewrote the root README as the beginner entry point for purpose, stack, setup, commands, API/data overview, safe changes, risks, and troubleshooting
- expanded the documentation index so each document has one clear role
- added an architecture change map, configuration reference, testing/debugging strategy, risk notes, glossary, deployment reference, and open questions
- marked the database and backend-persistence guides as historical instead of letting future-tense wording appear current
- aligned the feature checklist with the implemented Google auth route and the actual CI gates
- replaced stale Next.js 14 and `tailwind.config.js` guidance in `CLAUDE.md` with the current Next.js 15/Tailwind v4 structure
- replaced the generic Alembic README with project-specific migration instructions
- normalized the frontend environment example and documented the Google OAuth secret relationship

### Files changed

- `README.md`
- `CLAUDE.md`
- `frontend/.env.example`
- `backend/alembic/README`
- `docs/README.md`
- `docs/architecture/system-architecture.md`
- `docs/guides/database-setup-guide.md`
- `docs/guides/docker-setup-guide.md`
- `docs/implementation/backend-persistence-implementation-guide.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- compared routes, schemas, models, worker behavior, configuration, frontend callers, tests, Compose files, and CI against the updated docs
- `git diff --check` passed; Git reported line-ending conversion warnings only
- no application test suite was run because this change only updates documentation and the environment example

### Open questions

- confirm production secrets, migration state, Cloudinary, and Google OAuth configuration in the deployed environments
- choose a transactional email provider for password reset links
- decide whether public URL scanning needs private-network and metadata-address blocking
- choose the first browser end-to-end flows and add build/coverage gates to CI

## 2026-05-23 - Persist Issue Screenshots For Worker Scans

### Completed work

Fixed production worker-mode scan results so captured issue screenshots survive after the scan worker saves the completed scan without storing image blobs directly in PostgreSQL:

- added `screenshot_data_url` to persisted scan issue records
- added an Alembic migration for the new `scan_issues.screenshot_data_url` column
- added Cloudinary upload support for captured screenshots when `CLOUDINARY_URL` is configured
- saved Cloudinary image URLs when direct and worker-completed scans are persisted
- added explicit Cloudinary failure logging and an opt-in data URL fallback for failed uploads
- returned screenshot data URLs from saved scan detail responses
- preserved saved screenshot data URLs when the dashboard maps queued scan results back into live scan cards
- moved Docker Compose auth secrets to required environment variables instead of hardcoded values
- added backend repository coverage for screenshot persistence

### Why this was done

Production worker mode queues single-page scans and the dashboard reads the completed result from the saved scan API. The scanner already captured per-issue screenshots, but the repository dropped `screenshot_data_url` when writing issue records, so production results could appear to have no screenshots. Storing raw base64 screenshots in PostgreSQL would make scan records heavy, so configured production environments upload screenshots to Cloudinary and save only the returned image URL.

### Files changed

- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/services/page_scanner.py`
- `backend/alembic/versions/9848b576f070_persist_issue_screenshots.py`
- `backend/requirements.txt`
- `backend/tests/test_scan_repository_unit.py`
- `backend/tests/test_page_scanner_unit.py`
- `docker-compose.yml`
- `docker-compose.dev.yml`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/components/issues/IssueDetailPanel.tsx`
- `frontend/src/test/saved-scan-fixtures.ts`
- `frontend/src/lib/saved-scans.test.ts`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- `python -m pytest -q` passed for the backend suite.
- `npx tsc --noEmit` passed for the frontend.
- `npm test -- --run` passed for the frontend Vitest suite.

### Next step

Add `CLOUDINARY_URL` to both Render backend services, redeploy the backend and worker so dependencies install and Alembic applies the new column, then run a production scan and confirm saved scan issue cards include Cloudinary-hosted screenshots.

## 2026-03-12 - Backend Foundation

### Completed work

Implemented the first backend milestone for the project:

- created the FastAPI application entry point
- added root endpoint `GET /`
- added health endpoint `GET /health`
- confirmed the backend can run as a basic API service

### Why this was done

This establishes the minimum backend foundation before adding scan logic.

It proves:

- the backend framework is working
- the API structure exists
- the project has a verifiable first milestone

### Files involved

- `backend/app/main.py`
- `backend/requirements.txt`

### Verification

- confirmed the health endpoint returns a valid response
- confirmed FastAPI docs are available through `/docs`

### Outcome

The project now has a working backend service skeleton.

### Next step

Implement one-page scanning and return structured JSON results.

## 2026-03-12 - Single-Page Scan MVP

### Completed work

Implemented the first real scan feature in the backend:

- added `POST /scan/page`
- added request and response schemas
- added URL validation helper
- added page fetching logic
- added HTML parsing logic
- added baseline accessibility checks
- added issue summary generation

### Why this was done

This is the first end-to-end project feature.

It proves the system can:

- accept a public webpage URL
- retrieve the page
- inspect the HTML
- detect a small set of accessibility issues
- return structured results that a frontend can use later

### Files involved

- `backend/app/main.py`
- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/app/utils/url_utils.py`

### Checks currently implemented

- missing or empty page title
- missing `lang` on the `<html>` element
- image missing `alt`
- vague link text
- duplicate IDs
- heading level skips

### Verification

- compiled the backend app successfully
- ran a mocked HTML smoke test to confirm issues are detected
- ran a real scan against `https://example.com`

### Outcome

The backend can now scan one page and return structured JSON in a consistent format.

### Next step

Build the frontend page that submits a URL and displays scan results.

## 2026-03-12 - Local Backend Test Page

### Completed work

Added a deterministic local test route for backend validation:

- added `GET /test/page-bad`
- returned HTML with intentional accessibility issues
- updated architecture documentation to include the test route

### Why this was done

Testing only against public websites is unreliable because some pages may not trigger the current baseline checks.

This local route provides a predictable test target for:

- scanner validation
- demonstration
- screenshots for the report

### Files involved

- `backend/app/main.py`
- `docs/architecture/system-architecture.md`

### Verification

- backend code updated successfully
- route is available through the FastAPI application definition
- manual scan test against `http://127.0.0.1:8000/test/page-bad` returned 6 issues as expected
- returned issues matched the intended baseline checks:
  - `document-title`
  - `html-lang`
  - `image-alt`
  - `link-name`
  - `duplicate-id`
  - `heading-order`
- note: `scanned_at` is returned in UTC, so `2026-03-11T17:25:57+00:00` corresponds to `2026-03-12 00:25:57` in Asia/Bangkok

### Outcome

The project now has a stable local page that should trigger the current issue detection rules.

### Next step

Begin frontend integration so the URL can be submitted and results displayed without using Swagger UI.

## 2026-03-12 - Frontend Scan Dashboard

### Completed work

Implemented the first frontend MVP for the project:

- created a Next.js frontend scaffold
- added a scan page with URL input
- added a button to use the local backend test page
- connected the frontend to `POST /scan/page`
- displayed severity summary cards
- displayed issue details and recommendations
- enabled backend CORS for local frontend development

### Why this was done

This moves the project beyond backend-only testing.

It proves the system can now:

- accept user input through a UI
- send scan requests from the browser to the backend
- display structured results without using Swagger UI

### Files involved

- `frontend/package.json`
- `frontend/tsconfig.json`
- `frontend/next-env.d.ts`
- `frontend/next.config.ts`
- `frontend/app/layout.tsx`
- `frontend/app/page.tsx`
- `frontend/app/globals.css`
- `backend/app/main.py`
- `README.md`
- `docs/architecture/system-architecture.md`

### Verification

- frontend files created successfully
- backend CORS configured for local development
- backend code compiled successfully after the CORS update
- frontend dependencies installed successfully
- `npm run build` completed successfully for the Next.js app

### Outcome

The project now has a browser-based scan interface ready for local development and manual testing.

### Next step

Install frontend dependencies, run the Next.js app, and manually test the scan flow from the UI.

## 2026-03-12 - Repository Ignore Rules

### Completed work

Added a root `.gitignore` file for the project.

Ignored generated and local-only files including:

- Python virtual environments
- Python cache directories
- Next.js build output
- Node modules
- coverage output
- log files
- local environment files
- editor and OS metadata

### Why this was done

These files should not be pushed because they are either:

- machine-specific
- generated automatically
- reproducible from source files
- unnecessarily large or noisy in version control

### Files involved

- `.gitignore`

### Verification

- matched ignore rules to the directories currently present in the project:
  - `backend/venv/`
  - `backend/app/**/__pycache__/`
  - `frontend/node_modules/`
  - `frontend/.next/`

### Outcome

The repository is now set up to avoid committing local environments, caches, and build artifacts.

### Next step

Start tracking the source files only and continue frontend manual testing.

## 2026-03-12 - Source Location Hints In Scan Results

### Completed work

Extended the scan results to include source-location guidance:

- added optional `line` and `column` fields to scan issues
- added optional `source_hint` text to scan issues
- captured tag positions while parsing fetched HTML
- displayed location information in the frontend issue cards
- added a frontend note explaining the limitation on framework-generated sites

### Why this was done

The earlier UI told the user what the issue was, but not where to start fixing it.

This change makes the results more actionable by pointing to:

- the approximate line in the fetched HTML
- the matching opening tag or location hint

### Files involved

- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `frontend/app/page.tsx`
- `frontend/app/globals.css`
- `docs/architecture/system-architecture.md`

### Verification

- backend issue schema updated successfully
- parser logic updated to capture source positions from HTML parsing
- frontend updated to render location fields when available

### Outcome

Scan results can now show where an issue appears in the fetched HTML, which makes manual fixing easier.

### Next step

Re-run the local scan and verify that the UI now shows line, column, and source hint details for each issue.

## 2026-03-12 - DOM Path And Text Preview Hints

### Completed work

Improved issue identification for repeated elements:

- added `dom_path` to scan issues
- added `text_preview` to scan issues
- tracked ancestor context during HTML parsing
- captured heading text for heading-order issues
- displayed DOM path and text preview in the frontend results

### Why this was done

Line and column alone are not enough when a page contains many repeated tags such as multiple `<h3>` elements.

This change gives the user:

- the actual heading text when available
- the approximate DOM path to the element

### Files involved

- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `frontend/app/page.tsx`

### Verification

- parser updated to keep ancestor context and heading text
- frontend updated to render the new location hints

### Outcome

Repeated elements such as multiple headings can now be distinguished more clearly in scan results.

### Next step

Re-run a scan on a page with repeated headings and confirm the UI shows both the heading text and DOM path.

## 2026-03-12 - Improved Locator Guidance

### Completed work

Refined issue location hints so they are easier to use in practice:

- shortened noisy source hints
- fixed DOM path generation for void elements such as `meta`, `link`, and `img`
- limited DOM paths to the most useful tail section
- added a frontend "Best way to find it" instruction for each issue

### Why this was done

The earlier output was technically correct but too noisy to be useful on real websites.

This change makes the result easier to act on by giving:

- cleaner source snippets
- shorter DOM paths
- plain-language guidance for how to find the element in DevTools

### Files involved

- `backend/app/services/page_scanner.py`
- `frontend/app/page.tsx`
- `frontend/app/globals.css`

### Verification

- backend smoke test confirmed improved outputs such as:
  - heading text preview: `Any browser Any platform One API`
  - compact DOM path: `body > main > section.features_keug > div.container > div.row > div.col.col-6 > h3`
  - cleaner image source hint with image label and source

### Outcome

Issue results are now more usable for manual debugging and inspection in the browser.

### Next step

Restart the app, re-run the scan, and verify the new locator guidance is sufficient for manual fixes.


## 2026-03-12 - Issue Screenshots In Scan Results

### Completed work

Extended the scan results so each issue can include a screenshot of the affected page area:

- added `screenshot_data_url` to scan issues
- integrated Playwright-based screenshot capture in the backend
- captured contextual page clips around the detected element instead of tiny element-only snapshots
- displayed issue screenshots in the frontend issue cards
- updated setup documentation to include Playwright browser installation

### Why this was done

Text-only issue details were still too hard to act on for non-technical users or for pages with repeated components.

This change makes the output more user-friendly by showing the actual section of the page where the issue appears.

### Files involved

- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/requirements.txt`
- `frontend/app/page.tsx`
- `frontend/app/globals.css`
- `README.md`
- `docs/architecture/system-architecture.md`

### Verification

- Playwright Python package installed successfully
- Chromium browser installed successfully for Playwright
- backend compile check completed successfully
- backend smoke test confirmed screenshots are attached for:
  - `document-title`
  - `html-lang`
  - `image-alt`
  - `heading-order`

### Outcome

The scan UI can now show the page section that contains the issue, not just text metadata about the issue.

### Next step

Restart the backend and frontend, run a scan, and verify the screenshot thumbnails help the user identify the affected section quickly.
## 2026-03-20 - Docker Setup For Frontend And Backend

### Completed work

Containerized the current application stack:

- added a backend Dockerfile
- added a backend `.dockerignore`
- added a frontend Dockerfile
- added a frontend `.dockerignore`
- added a root `docker-compose.yml`
- added Docker run instructions to the README
- added a dedicated step-by-step Docker setup guide

### Why this was done

The project had working local run steps, but setup still depended on the machine having the correct tools installed and configured manually.

This Docker setup was added to:

- standardize the runtime environment
- make the frontend and backend easier to start together
- include Playwright browser setup inside the backend image
- reduce setup friction for later testing, demo, and supervision

### Files involved

- `backend/Dockerfile`
- `backend/.dockerignore`
- `frontend/Dockerfile`
- `frontend/.dockerignore`
- `docker-compose.yml`
- `README.md`
- `docs/guides/docker-setup-guide.md`

### Verification

- Dockerfiles created for both services
- Docker Compose file created for the full stack
- Docker Compose configuration validated successfully using `docker compose config`
- inline comments added to Docker files for readability

### Outcome

The project now has a documented container-based startup path for both frontend and backend.

### Next step

Run `docker compose up --build`, verify both services in the browser, and then decide whether a separate Docker-based development workflow with hot reload is needed.
## 2026-03-20 - Docker Development Workflow

### Completed work

Added a separate Docker-based development workflow:

- added `backend/Dockerfile.dev`
- added `frontend/Dockerfile.dev`
- added `docker-compose.dev.yml`
- documented how to use the development Docker workflow

### Why this was done

The existing Docker setup was suitable for a production-style run, but not ideal for active development because it required rebuild-oriented usage.

This development workflow was added to:

- support hot reload for frontend and backend
- reduce rebuild time during coding
- keep production-style and development-style Docker usage separate
- improve day-to-day implementation speed

### Files involved

- `backend/Dockerfile.dev`
- `frontend/Dockerfile.dev`
- `docker-compose.dev.yml`
- `README.md`
- `docs/guides/docker-setup-guide.md`

### Verification

- development Dockerfiles created for frontend and backend
- development Docker Compose file created
- README updated with the dev startup command
- Docker guide updated with development workflow instructions

### Outcome

The project now has both a production-style Docker workflow and a development-focused Docker workflow with hot reload.

### Next step

Run `docker compose -f docker-compose.dev.yml up --build`, edit a frontend and backend file, and confirm the containers reload without a full rebuild.

## 2026-03-20 - Render Backend Deployment Preparation

### Completed work

Prepared the backend for deployment on Render:

- updated backend CORS handling to support environment-configured frontend origins
- kept local frontend origins for development
- documented the Render backend service field values needed for Docker deployment

### Why this was done

The backend previously allowed requests only from localhost frontend URLs.

That would cause browser CORS failures once the frontend is deployed to a public Render domain.

This update makes the backend deployment-ready by allowing the production frontend origin to be injected through Render environment variables instead of being hardcoded in source.

### Files involved

- `backend/app/main.py`
- `docs/tracking/implementation-log.md`

### Verification

- confirmed the FastAPI CORS middleware now reads:
  - `FRONTEND_URL`
  - `CORS_ALLOWED_ORIGINS`
- confirmed the origin list still includes local development URLs
- Render deployment verification is still pending and should be completed after the backend and frontend services are live

### Outcome

The backend can now be configured to accept requests from both local development and the deployed Render frontend without editing source code again for each environment.

### Next step

Deploy the backend and frontend on Render, set `FRONTEND_URL` on the backend service, set `NEXT_PUBLIC_API_BASE_URL` on the frontend service, and verify that a browser scan request completes without a CORS error.

## 2026-03-20 - Vercel Frontend Deployment Preparation

### Completed work

Prepared the project for a Vercel frontend deployment:

- updated the frontend test-page shortcut to use the configured API base URL instead of hardcoded localhost
- extended backend CORS configuration to support an optional origin regex for hosted preview deployments

### Why this was done

The frontend previously included a localhost-only test-page shortcut, which would not work after deployment.

Also, exact-origin CORS configuration is enough for a single production domain, but hosted preview deployments often use changing subdomains.

These updates reduce deployment friction by making the frontend and backend more environment-aware.

### Files involved

- `frontend/app/page.tsx`
- `backend/app/main.py`
- `docs/tracking/implementation-log.md`

### Verification

- confirmed the frontend test URL now resolves from `NEXT_PUBLIC_API_BASE_URL`
- confirmed the backend now supports:
  - `FRONTEND_URL`
  - `CORS_ALLOWED_ORIGINS`
  - `CORS_ALLOWED_ORIGIN_REGEX`
- local production-build verification is still pending because the Windows sandbox interrupted the `npm run build` check

### Outcome

The frontend is now better aligned with Vercel deployment, and the backend can be configured to accept either a single Vercel production origin or a pattern for preview deployments.

### Next step

Deploy the frontend to Vercel, set `NEXT_PUBLIC_API_BASE_URL` to the Render backend URL, and if preview deployments need API access, configure `CORS_ALLOWED_ORIGIN_REGEX` on the backend to match the Vercel preview domain pattern.

## 2026-04-01 - axe-core Integration

### Completed work

Integrated axe-core standards-based accessibility analysis into the scan pipeline:

- created `backend/app/services/axe_scanner.py` as the axe-core integration module
- axe-core JavaScript library is downloaded from CDN and cached in memory on first scan
- axe-core runs inside the existing Playwright browser session alongside screenshot capture
- axe-core results are mapped to the project `ScanIssue` format with severity, WCAG criteria, and recommendations
- added deduplication logic that merges custom checks with axe-core findings
- overlapping rules (document-title, html-lang, image-alt, link-name, duplicate-id, heading-order) keep the custom version enriched with WCAG tags from axe-core
- non-overlapping axe-core rules are appended as new issues
- added `wcag_criteria` field to `ScanIssue` for WCAG success criteria references
- added `source` field to `ScanIssue` to indicate detection origin (custom, axe-core, or both)
- restructured `page_scanner.py` to use a single Playwright session for both axe-core analysis and screenshot capture
- updated frontend issue cards to display WCAG criteria as visual pills
- updated frontend to show detection source (custom, axe-core, or both) on each issue
- updated frontend to render axe-core help URLs as clickable links in recommendations
- expanded the local test page to trigger additional axe-core rules including color contrast, button name, form labels, marquee, and table headers
- added CSS styles for WCAG tags, source pills, and help links

### Why this was done

The previous scan pipeline relied on 6 custom HTML-based checks. While useful for proving the pipeline, they covered only a small fraction of WCAG success criteria.

axe-core is an industry-standard accessibility engine maintained by Deque Systems. Integrating it gives the project:

- coverage of WCAG 2.0 A/AA, WCAG 2.1 A/AA, and best-practice rules
- detection of issues the custom parser cannot catch (color contrast, ARIA misuse, form accessibility, table structure, etc.)
- WCAG success criteria references for each issue, improving academic credibility
- alignment with the same engine used by Google Lighthouse and browser DevTools

### Files involved

- `backend/app/services/axe_scanner.py` (new)
- `backend/app/services/page_scanner.py` (modified)
- `backend/app/schemas/scan.py` (modified)
- `backend/app/main.py` (modified)
- `frontend/app/page.tsx` (modified)
- `frontend/app/globals.css` (modified)
- `docs/tracking/implementation-log.md` (this file)
- `docs/architecture/system-architecture.md` (modified)

### axe-core rules now active

The integration runs axe-core with the following rule tag sets:

- `wcag2a` — WCAG 2.0 Level A
- `wcag2aa` — WCAG 2.0 Level AA
- `wcag21a` — WCAG 2.1 Level A
- `wcag21aa` — WCAG 2.1 Level AA
- `best-practice` — industry best practices

This covers dozens of additional rules beyond the original 6, including:

- color contrast (color-contrast)
- button accessible names (button-name)
- form input labels (label, select-name)
- ARIA attribute validity (aria-valid-attr, aria-roles)
- table headers (td-headers-attr)
- landmark structure (region, landmark-*)
- deprecated HTML elements (marquee)
- and many more

### Deduplication strategy

When both custom checks and axe-core detect the same rule:

1. The custom check version is kept because it includes line/column positions and source hints from raw HTML parsing
2. WCAG criteria from axe-core are added to the custom issue
3. The issue source is marked as "both"
4. The axe-core duplicate is discarded

When axe-core detects a rule not covered by custom checks:

1. The axe-core issue is included with full detail
2. The issue source is marked as "axe-core"

### Architectural change

The Playwright browser session was previously used only for screenshots. It now serves two purposes in a single session:

1. axe-core injection and analysis
2. contextual screenshot capture for all issues

This avoids launching the browser twice and keeps scan latency reasonable.

### Verification

- axe_scanner.py module created with CDN-based script caching, result mapping, WCAG tag formatting, and merge logic
- page_scanner.py restructured to run axe-core before screenshots in one Playwright session
- ScanIssue schema extended with wcag_criteria and source fields
- frontend updated to render WCAG pills, source indicators, and clickable help links
- test page expanded with additional elements that trigger axe-core rules
- graceful fallback: if axe-core fails to load or run, the scan falls back to custom checks only

### Outcome

The scan pipeline now detects significantly more accessibility issues using industry-standard axe-core rules while preserving the original custom checks that provide source-level location hints.

### Next step

Run the backend and frontend, scan the test page, and verify that both custom and axe-core issues appear in the results with WCAG criteria tags and correct source indicators.

## 2026-04-01 - Dashboard UI Redesign

### Completed work

Replaced the single-page hero layout with a full dashboard interface:

- added a sidebar navigation with icons (Dashboard, Issues, Scan History, Reports, Preferences)
- added a top bar with URL input, scan mode selector, test-page shortcut, and scan button
- added an animated progress bar with stage-aware status messages during scans
- added four summary metric cards (Total, High, Medium, Low)
- added a severity breakdown panel with horizontal bar chart and top-rules list
- added a scan details panel showing URL, timestamp, and issue counts
- added a filterable issues list with severity toggle buttons (All, High, Medium, Low)
- added expandable issue rows that reveal screenshots, WCAG tags, element info, DOM paths, source hints, recommendations, and locator guidance
- switched from serif typography to Inter via next/font/google
- added responsive layout with collapsible sidebar on mobile and adaptive grid breakpoints
- preserved all existing API integration and data types

### Why this was done

The previous frontend was a vertically-stacked page with a hero section and a flat list of issues. While functional, it did not match the dashboard-style interface expected for the final project.

This redesign brings the frontend in line with the mockup provided, giving it a professional dashboard feel with:

- at-a-glance metrics visible before scrolling
- severity filtering to focus on what matters
- expandable detail views to reduce visual clutter
- a sidebar that establishes the application structure for future views

### Files involved

- `frontend/app/layout.tsx` (modified — added Inter font)
- `frontend/app/globals.css` (rewritten — dashboard styles)
- `frontend/app/page.tsx` (rewritten — dashboard component)

### Key improvements over the reference mockup

- real API integration instead of demo data
- simulated progress bar during actual backend scan calls
- expandable issue details with screenshots, WCAG criteria, source hints, and DOM paths
- "Learn more" links extracted from axe-core recommendations
- locator hints for finding elements in DevTools
- responsive sidebar that collapses to an overlay on mobile
- accessible markup (button elements for nav, aria-label on toggle)

### Verification

- `npm run build` completed successfully with zero errors
- all existing TypeScript types preserved and used correctly
- layout renders the dashboard shell with sidebar, topbar, and scrollable content area

### Outcome

The frontend now presents a professional dashboard interface that matches the project's target design while keeping all existing scan functionality intact.

### Next step

Run the full stack locally, perform a scan, and verify that metrics, severity breakdown, issue filtering, and expandable details all work correctly with real backend data.

## 2026-04-01 - shadcn/ui Dropdown Refresh

### Completed work

Improved the dashboard dropdown by introducing shadcn/ui into the frontend stack:

- installed Tailwind CSS v4 so shadcn/ui components can be used in the Next.js app
- added shadcn/ui project configuration (`components.json`) and PostCSS config for Tailwind
- generated the official shadcn/ui `Select` component and supporting `cn` utility
- replaced the native scan-mode `<select>` in the dashboard top bar with the shadcn/ui select component
- mapped the existing dashboard palette into shadcn-compatible theme tokens so the new control matches the current visual language
- kept the mobile behavior that hides the scan-mode control below the tablet breakpoint

### Why this was done

The previous native browser `<select>` looked visually out of place compared with the rest of the redesigned dashboard.

This change improves UI consistency by:

- using a reusable component from a modern UI library instead of browser-default form styling
- making the dropdown visually consistent with the dashboard input, cards, and buttons
- laying the groundwork for reusing shadcn/ui primitives for future frontend refinements

### Files involved

- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/tsconfig.json`
- `frontend/postcss.config.mjs`
- `frontend/components.json`
- `frontend/lib/utils.ts`
- `frontend/components/ui/select.tsx`
- `frontend/app/page.tsx`
- `frontend/app/globals.css`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/implementation-log.md`

### Verification

- installed the required frontend dependencies for Tailwind CSS v4, shadcn/ui helpers, and the generated select component
- confirmed the dashboard page renders the shadcn/ui select markup in place of the native `<select>`
- ran `npm run build` successfully after the integration

### Outcome

The dashboard now uses a reusable shadcn/ui dropdown that looks more consistent with the rest of the interface, and the frontend project is prepared to adopt additional shadcn/ui components later.

### Next step

Replace other ad-hoc dashboard controls with shared component primitives where it improves clarity without disrupting the current layout.

## 2026-04-07 - Frontend Source Reorganization And Dashboard Refactor

### Completed work

Reorganized and documented the current frontend implementation:

- moved the frontend source tree to a `src/`-based structure
- fixed frontend import alias resolution to target `src/*`
- updated shadcn/ui configuration to point at `src/app/globals.css`
- updated the home dashboard to render inside the shared `DashboardShell`
- refactored the oversized home dashboard page into smaller feature components and a dedicated scan hook
- created a project feature checklist document capturing implemented and missing work
- refreshed architecture and README documentation so current status better matches the codebase

### Why this was done

The frontend had become harder to maintain because:

- source files were no longer aligned with the intended `src/` layout
- the home page contained too much logic and UI in one file
- project documentation no longer matched the actual implementation status

This update improves maintainability and makes project tracking more reliable for future implementation and reporting.

### Files involved

- `frontend/tsconfig.json`
- `frontend/components.json`
- `frontend/src/app/page.tsx`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/components/home/types.ts`
- `frontend/src/components/home/constants.ts`
- `frontend/src/components/home/utils.ts`
- `frontend/src/components/home/ScanToolbar.tsx`
- `frontend/src/components/home/ProgressPanel.tsx`
- `frontend/src/components/home/MetricsGrid.tsx`
- `frontend/src/components/home/OverviewPanels.tsx`
- `frontend/src/components/home/IssuesSection.tsx`
- `frontend/src/components/home/IssueRow.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- regenerated Next route types after the source move
- ran `npx tsc --noEmit` successfully after the alias update
- ran `npx tsc --noEmit` successfully after the home page refactor
- manually reviewed current frontend routes to identify implemented versus missing pages

### Outcome

The frontend codebase is more maintainable, the home dashboard is split into focused modules, and the project now has an explicit checklist describing implemented and unimplemented features.

### Next step

Decide whether to implement the missing sidebar destinations first or remove those links until history, reports, and preferences are actually available.

## 2026-04-07 - Documentation Clarification For AI-Related Features

### Completed work

Updated the project documentation to make the implemented intelligent analysis features explicit:

- added an AI / intelligent-analysis section to the feature checklist
- clarified in the architecture document which automated analysis and guidance features are already implemented
- separated implemented automated analysis from not-yet-implemented generative AI functionality

### Why this was done

The project documentation did not clearly show the currently implemented analysis features, which made it easy to read the implementation status as if no AI-related or intelligent automation features had been added yet.

This clarification improves accuracy by distinguishing:

- implemented automated analysis and repair-guidance support
- not-yet-implemented generative AI or LLM-based remediation features

### Files involved

- `docs/tracking/feature-checklist.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/implementation-log.md`

### Verification

- reviewed the current backend scan pipeline in `backend/app/services/page_scanner.py`
- reviewed the axe-core integration in `backend/app/services/axe_scanner.py`
- confirmed that the implemented features are rules-based and automation-driven, but not LLM-based

### Outcome

The documentation now explicitly lists the implemented intelligent analysis features without overstating the current system as using generative AI.

### Next step

If the project overview document defines a specific planned AI feature set, close the `.docx` file and align the docs wording with that source document exactly.

## 2026-04-07 - Documentation Alignment With Project Overview

### Completed work

Read the latest `project_overview.docx` and aligned the project documentation with its intended target scope:

- confirmed the overview defines the long-term AI feature as real-time LLM-generated repair guidance and corrected code examples
- clarified in the docs that this LLM layer is planned but not implemented yet
- updated the architecture and README so the intended AI scope, multi-page crawl scope, persistence, and report export scope are visible

### Why this was done

The project overview describes a broader target system than the current implementation. Without reflecting that in the docs, it was too easy to confuse:

- what the final project is intended to become
- what is actually implemented today

This update makes the documentation more faithful to the approved project direction while keeping implementation status accurate.

### Files involved

- `documents/project_overview.docx` (source reference)
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/implementation-log.md`

### Verification

- extracted the text content from `project_overview.docx`
- confirmed the overview explicitly includes:
  - multi-page crawling
  - AI-generated repair suggestions
  - corrected code examples
  - persistent scan history
  - PDF and CSV export
- updated project docs without changing implemented feature claims

### Outcome

The documentation now distinguishes more clearly between the current implemented system and the broader AI-enabled target system described in the project overview.

### Next step

Update the PRD, SRS, or final report draft so the same implemented-versus-planned distinction is consistent across all project documents.

## 2026-04-07 - Scan History Page

### Completed work

Implemented the Scan History page as a new dashboard view:

- created the `Scan` type and `MOCK_SCANS` mock data module
- created the scan history page at `/scan-history` inside the dashboard layout
- built five focused components: `ScanHistoryMetrics`, `ScanHistoryFilterBar`, `CompareBanner`, `ScanHistoryRow`, `ScanHistoryList`
- implemented client-side filtering by search query, scan status, and scan mode
- implemented client-side sorting (newest, oldest, most/fewest issues)
- implemented compare mode with checkbox selection (max 2 scans)
- implemented animated progress bar for running scans
- used the existing `Badge` component for severity chips
- used the existing `Input`, `Select`, `Button`, and `ScrollArea` shadcn/ui components
- followed the design system tokens from `globals.css` and `CLAUDE.md` throughout
- updated the sidebar nav link to `/scan-history`

### Why this was done

The sidebar had a Scan History link pointing to a route that did not exist. This page fills that gap and provides the scan history view described in the reference design, including:

- at-a-glance scan metrics
- filterable and sortable scan list
- status indicators (running, complete, error)
- severity breakdown per scan
- accessibility score display
- compare mode for side-by-side scan selection

### Files involved

- `frontend/src/lib/mock-scans.ts` (new)
- `frontend/src/app/(dashboard)/scan-history/page.tsx` (new)
- `frontend/src/components/scan-history/ScanHistoryMetrics.tsx` (new)
- `frontend/src/components/scan-history/ScanHistoryFilterBar.tsx` (new)
- `frontend/src/components/scan-history/CompareBanner.tsx` (new)
- `frontend/src/components/scan-history/ScanHistoryRow.tsx` (new)
- `frontend/src/components/scan-history/ScanHistoryList.tsx` (new)
- `frontend/src/components/dashboard/DashboardShell.tsx` (modified — nav href)
- `docs/tracking/implementation-log.md` (this file)

### Verification

- `npx tsc --noEmit` passed with zero errors after all files were created
- all components follow existing patterns from the Issues page and dashboard home
- severity chips use the `Badge` component with existing severity variants
- no inline styles — Tailwind classes only
- no new npm dependencies added

### Outcome

The Scan History page is now a functional dashboard view with mock data, ready for API integration when the backend scan history endpoint is implemented.

### Next step

Connect the scan history page to a real backend endpoint, replace mock data with API calls, and implement real pagination.

## 2026-04-07 - Database Setup Guide

### Completed work

Added a new database setup guide for the next persistence milestone:

- created `docs/guides/database-setup-guide.md`
- documented PostgreSQL local setup through Docker Compose
- documented backend package installation for `SQLAlchemy`, `Alembic`, and `psycopg`
- documented `DATABASE_URL` examples for both local backend runs and Docker backend runs
- documented Alembic initialization and first migration commands
- documented common database setup problems and quick repeat steps
- added the new guide to the README documentation list

### Why this was done

The project is preparing to move from mock scan history to real persisted scan records.

That next step needs a clear setup guide so the database environment can be reproduced without guesswork.

### Files involved

- `docs/guides/database-setup-guide.md` (new)
- `README.md`
- `docs/tracking/implementation-log.md`

### Verification

- checked the current Docker documentation style in `docs/guides/docker-setup-guide.md`
- aligned the new guide to the same step-by-step format
- confirmed the guide includes the required commands, run locations, and troubleshooting notes

### Outcome

The project now has a dedicated beginner-friendly guide for setting up PostgreSQL and the backend migration toolchain before implementing persistence.

### Next step

Add the actual PostgreSQL service to the Compose files, install the backend database packages, and initialize Alembic in the backend.

## 2026-04-07 - Compose Database Wiring Fix

### Completed work

Corrected the Docker Compose database wiring for both production-style and development-style stacks:

- removed `DATABASE_URL` from the `db` service in both Compose files
- added `DATABASE_URL` to the `backend` service in both Compose files
- added backend dependency on the `db` health check in both Compose files
- clarified the database setup guide so it explicitly shows `DATABASE_URL` belongs in the backend service block

### Why this was done

The database connection string was added to the wrong container.

`postgresql+psycopg://postgres:postgres@db:5432/accessibility_assistant` is correct for the backend container, but it should be passed to the backend process, not to the PostgreSQL container itself.

### Files involved

- `docker-compose.yml`
- `docker-compose.dev.yml`
- `docs/guides/database-setup-guide.md`
- `docs/tracking/implementation-log.md`

### Verification

- checked both Compose files against the guide
- corrected the invalid YAML environment entry
- aligned the Compose files with the intended backend-to-database connection model

### Outcome

Both Compose files now express the correct container responsibilities:

- `db` starts PostgreSQL
- `backend` receives `DATABASE_URL`
- the backend waits for PostgreSQL health before starting

### Next step

Run `docker compose config` for both files, then build and start the stack to confirm the database container and backend container come up in the correct order.


## 2026-04-07 - Documentation Reorganization And Persistence Guide

### Completed work

Reorganized the project documentation and added a beginner-friendly implementation document before backend persistence coding begins:

- created a docs index at `docs/README.md`
- reorganized the docs folder into `architecture`, `guides`, `implementation`, and `tracking`
- moved the existing architecture, guide, and tracking files into their new folders
- created `docs/implementation/backend-persistence-implementation-guide.md`
- updated documentation references so the new structure is consistent

### Why this was done

The documentation had grown, but all files were still stored in one flat folder.

That made the docs harder to navigate and made it less clear which files were for setup, which were for architecture, and which were for project tracking.

The new implementation guide was added so the backend persistence task can be understood clearly before coding starts.

### Files involved

- `docs/README.md` (new)
- `docs/architecture/system-architecture.md`
- `docs/guides/docker-setup-guide.md`
- `docs/guides/database-setup-guide.md`
- `docs/implementation/backend-persistence-implementation-guide.md` (new)
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`
- `README.md`

### Verification

- checked the existing documentation references before moving files
- reorganized the docs into grouped folders
- updated the main README documentation list
- confirmed the new persistence implementation guide was created for future reference

### Outcome

The documentation is now easier to browse, and the backend persistence task now has a clear beginner-friendly implementation reference before any code changes begin.

### Next step

Use the new persistence implementation guide to start the backend database integration work in a structured order.

## 2026-04-07 - Backend Scan Persistence And Saved Scan APIs

### Completed work

Implemented the first real persistence milestone for the backend:

- added SQLAlchemy database configuration in `backend/app/db.py`
- added ORM base model setup in `backend/app/models/base.py`
- added `ScanRun` and `ScanIssueRecord` models in `backend/app/models/scan.py`
- added saved-scan response schemas in `backend/app/schemas/history.py`
- extended `ScanPageResponse` to include optional `scan_id`
- added scan repository functions for saving, listing, and loading scans
- updated `POST /scan/page` to save successful scan results into PostgreSQL
- updated `POST /scan/page` to save failed scan attempts with `status="error"`
- added `GET /scans` for saved scan summaries
- added `GET /scans/{scan_id}` for saved scan details
- wired Alembic to the real SQLAlchemy metadata and database URL
- replaced the placeholder migration with real `scan_runs` and `scan_issues` table creation
- updated project docs so the current architecture and feature status match the implementation

### Why this was done

The project had database setup instructions and Docker wiring, but the application still behaved like a stateless scanner.

That meant:

- scan history could not use real backend data
- saved scan detail views could not be built yet
- scan results disappeared after each request
- the database existed, but the backend was not using it

This milestone turns persistence into a real backend feature and prepares the frontend for real history integration.

### Files involved

- `backend/app/db.py`
- `backend/app/main.py`
- `backend/app/models/base.py`
- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/history.py`
- `backend/app/schemas/scan.py`
- `backend/alembic/env.py`
- `backend/alembic.ini`
- `backend/alembic/versions/9848b576f059_create_scan_tables.py`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`
- `README.md`

### Verification

- imported the FastAPI app successfully after the persistence changes
- ran `alembic upgrade head` successfully to create the database tables
- executed a repository smoke test that:
  - saved a completed scan
  - loaded it back by ID
  - listed it through the saved-scan query
  - removed the temporary test record after verification
- confirmed the new routes exist in `backend/app/main.py`

### Outcome

The backend now saves scan results in PostgreSQL and exposes saved scan APIs that the frontend can use next.

### Next step

Connect the frontend scan history page to `GET /scans`, then connect the issues view to `GET /scans/{scan_id}` so the UI can stop relying on mock data.

## 2026-04-07 - Frontend Saved Scan History Integration

### Completed work

Connected the dashboard history and issues views to the real backend persistence APIs:

- added a shared frontend API base module in `frontend/src/lib/api.ts`
- added saved-scan fetch helpers and mapping utilities in `frontend/src/lib/saved-scans.ts`
- updated the scan history page to load real data from `GET /scans`
- added frontend loading and error states for the scan history page
- changed history row selection so it opens the issues page with `scanId`
- updated the issues page to load saved scan details from `GET /scans/{scan_id}`
- mapped saved backend issues into the dashboard issues UI model
- updated issue filters, counts, and badges to use the backend severity model `high / medium / low`
- added real scan selection in the issues page header instead of hardcoded scan options
- updated project docs to reflect that scan history and saved scan detail views now use backend data

### Why this was done

The backend persistence APIs were already implemented, but the frontend still used mock data for both history and issue inspection.

That meant:

- the user could save scans, but not see those saved scans in the UI
- the history page looked complete but was not connected to real backend records
- the issues page could not inspect a real saved scan after selecting it from history

This step closes that gap and makes the dashboard use the saved-scan backend for real data.

### Files involved

- `frontend/src/lib/api.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/components/home/constants.ts`
- `frontend/src/components/home/types.ts`
- `frontend/src/components/ui/badge.tsx`
- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `frontend/src/components/scan-history/ScanHistoryList.tsx`
- `frontend/src/components/scan-history/ScanHistoryMetrics.tsx`
- `frontend/src/components/scan-history/ScanHistoryRow.tsx`
- `frontend/src/app/(dashboard)/issues/page.tsx`
- `frontend/src/components/issues/IssueFilterBar.tsx`
- `frontend/src/components/issues/IssueCountBar.tsx`
- `frontend/src/components/issues/IssueList.tsx`
- `frontend/src/components/issues/IssueDetailPanel.tsx`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`
- `README.md`

### Verification

- ran `npx tsc --noEmit` successfully in `frontend/`
- confirmed the scan history page now requests paged saved scans instead of using `MOCK_SCANS`
- confirmed the issues page now requests saved scan detail instead of using `MOCK_ISSUES`
- confirmed history row navigation now points to `/issues?scanId=<id>`

### Outcome

The frontend dashboard can now browse real saved scans and inspect real saved issue records from the backend.

### Next step

Connect the home dashboard scan result to the saved-scan issues page, then decide whether report export or compare mode should be implemented next.

## 2026-04-24 - Dashboard to Issues View Connection

### Completed work

Connected the home dashboard's live scan result to the saved-scan issues view:

- extended `OverviewPanels.tsx` to display a "View Detailed Report" button when a scan completes successfully
- configured the button to open `/issues?scanId={scan_id}` in a new browser tab, allowing the user to preserve the high-level dashboard metrics while exploring issue details
- marked the corresponding gap in `feature-checklist.md` as completed

### Why this was done

Although the dashboard displayed real scan metrics and issue excerpts, the user lacked an intuitive path to view the permanently stored scan details that the API had just saved.

By adding this button to the Scan Details panel pane, the user can easily explore the issue details in a deep-dive view using existing infrastructure, completing the loop between "requesting a scan" and "reviewing a saved scan report".

### Files involved

- `frontend/src/components/home/OverviewPanels.tsx`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- ran the frontend locally and confirmed that the "View Detailed Report" button successfully renders when a scan completes.
- verified the button accurately constructs the URL with the backend-provided `scan_id`.
- verified clicking the button opens the dedicated issues page in a new tab.

### Outcome

The dashboard correctly offloads complex report-view investigations to the dedicated issues page, bridging the gap between initiating a new scan and examining its persistent record.

### Next step

Decide whether report export or real comparison logic for the scan history compare mode should be tackled next.

## 2026-04-24 - Reports And Preferences Page UI

### Completed work

Implemented the full UI for the Reports and Preferences pages based on the provided HTML design mockups:

**New shadcn/ui primitives (3 components)**

- created `Switch` component using Radix `@radix-ui/react-switch`
- created `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` components using Radix `@radix-ui/react-tabs`
- created `Dialog`, `DialogTrigger`, `DialogContent`, `DialogHeader`, `DialogTitle`, `DialogDescription`, `DialogFooter`, `DialogClose` components using Radix `@radix-ui/react-dialog`
- all three follow the same pattern as the existing `Button`, `Input`, `Badge`, and `Select` primitives

**Preferences page (`/preferences`)**

- created a settings page with a left-side section navigation and a scrollable settings body
- created `PreferencesNav` — sticky sidebar with scroll-to-section navigation
- created `SectionCard` and `FieldRow` — reusable card wrappers for consistent section styling
- created `AiProviderSection` — provider tabs (OpenAI, DeepSeek, Anthropic), API key input with reveal toggle, model select, connection status indicator, active provider dropdown, auto-suggest toggle
- created `CrawlDefaultsSection` — scan mode radio cards (Single/Multi/Sitemap), page limit and crawl depth number inputs, request delay and timeout fields, ignored URL tag input with add/remove, domain and robots.txt toggles
- created `WcagStandardSection` — WCAG version radio (2.1/2.2), conformance level cards (A/AA/AAA) with descriptions, best-practice toggle
- created `NotificationsSection` — scan complete toggle, score threshold alert with number input, severity alert toggles with color-coded pills
- created `AppearanceSection` — theme cards (Light/Dark/System) with mini-preview blocks, density radio (Compact/Default/Comfortable), WCAG reference toggle, animate scan progress toggle
- created `DangerZoneSection` — clear scan history and reset preferences buttons with confirmation dialogs using the new Dialog component
- created `SaveBar` — sticky bottom bar that appears when the user makes changes, with discard and save buttons
- added toast notification for save/discard/danger zone actions

**Reports page (`/reports`)**

- created a report view page with static demo data matching the HTML mockup
- created `report-data.ts` — static demo data constants for all report sections
- created `ExportBar` — dark-themed header with Print, CSV, and PDF export buttons
- created `ReportHeader` — breadcrumb navigation, URL title, scan metadata (date, mode, pages, issues, WCAG level, duration), status badge
- created `ScoreRing` — SVG donut chart with animated stroke-dashoffset, color-coded by score threshold
- created `SummaryGrid` — three-column grid containing the score ring, severity breakdown bars, and WCAG principles cards (Perceivable, Operable, Understandable, Robust)
- created `PagesTab` — expandable table of crawled pages with per-page severity counts and element-level issue details
- created `CategoriesTab` — accordion of issue categories (Images & Alt Text, Colour & Contrast, Keyboard & Focus, Forms & Labels, ARIA & Semantics) with severity breakdowns
- created `AiSuggestionsTab` — AI repair suggestion cards with severity badges, confidence indicators, explanations, code diffs (removed/added), and action buttons (Apply fix, Copy patch, Dismiss)
- wired all tabs using the new Tabs component from shadcn/ui

**Dashboard shell fix**

- updated the Preferences sidebar link to use pathname-based active styling, matching the logic used by the main navigation items

### Why this was done

The project had functional Dashboard, Issues, and Scan History pages but was missing the Reports and Preferences modules. Both were listed as not implemented in the feature checklist.

The Reports page provides a detailed view of scan results with severity breakdown, WCAG principle analysis, expandable page-level details, and AI-powered repair suggestions. The Preferences page provides a settings interface for configuring AI providers, crawl defaults, WCAG standards, notifications, and appearance.

Both pages were designed to match the existing design system exactly — using only Tailwind CSS v4 utility classes and shadcn/ui components, with zero custom CSS files. This ensures visual and code consistency across all pages.

### Design system alignment

Before building the pages, a design system audit was performed across all existing pages to document the established patterns:

- all styling uses Tailwind CSS v4 utility classes inline, no separate CSS files per component
- shadcn/ui components (`Button`, `Input`, `Select`, `Badge`) are used for all interactive elements
- CSS custom properties from `globals.css` are referenced via Tailwind `var()` syntax
- cards use `rounded-[var(--radius-lg)] border-[0.5px] border-border bg-card` consistently
- severity colours use `--high`, `--medium`, `--low` and `--severity-critical`, `--severity-serious`, `--severity-moderate`, `--severity-minor` tokens

The new pages follow these patterns exactly.

### Files involved

New files:

- `frontend/src/components/ui/switch.tsx`
- `frontend/src/components/ui/tabs.tsx`
- `frontend/src/components/ui/dialog.tsx`
- `frontend/src/app/(dashboard)/preferences/page.tsx`
- `frontend/src/components/preferences/PreferencesNav.tsx`
- `frontend/src/components/preferences/SectionCard.tsx`
- `frontend/src/components/preferences/AiProviderSection.tsx`
- `frontend/src/components/preferences/CrawlDefaultsSection.tsx`
- `frontend/src/components/preferences/WcagStandardSection.tsx`
- `frontend/src/components/preferences/NotificationsSection.tsx`
- `frontend/src/components/preferences/AppearanceSection.tsx`
- `frontend/src/components/preferences/DangerZoneSection.tsx`
- `frontend/src/components/preferences/SaveBar.tsx`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/components/reports/report-data.ts`
- `frontend/src/components/reports/ExportBar.tsx`
- `frontend/src/components/reports/ReportHeader.tsx`
- `frontend/src/components/reports/ScoreRing.tsx`
- `frontend/src/components/reports/SummaryGrid.tsx`
- `frontend/src/components/reports/PagesTab.tsx`
- `frontend/src/components/reports/CategoriesTab.tsx`
- `frontend/src/components/reports/AiSuggestionsTab.tsx`

Modified files:

- `frontend/src/components/dashboard/DashboardShell.tsx`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- ran `npx tsc --noEmit` in `frontend/` with zero type errors
- ran `npx next build` successfully with zero build errors
- visually verified the Preferences page in the browser at `http://localhost:3000/preferences`:
  - sidebar highlights "Preferences" as active
  - all six section cards render correctly
  - side navigation is visible and functional
  - theme switching triggers the sticky save bar
  - danger zone dialogs open and close correctly
- visually verified the Reports page in the browser at `http://localhost:3000/reports`:
  - dark export bar renders with Print, CSV, PDF buttons
  - report header shows breadcrumb, URL, and metadata
  - summary grid shows score ring (57/100), severity bars, and WCAG principle cards
  - Pages Crawled tab shows expandable rows with severity counts
  - AI Repair Suggestions tab shows code diffs with confidence badges

### Outcome

The frontend now has complete UI implementations for both the Reports and Preferences pages. Both pages are built entirely with the project's standardised design system (Tailwind CSS v4 + shadcn/ui) and integrate seamlessly with the existing dashboard navigation.

### Next step

Connect the Reports page to real saved scan data from the backend instead of static demo data. Implement actual preference persistence (localStorage or backend API). Add export functionality (CSV/PDF) to the Reports page.

## 2026-04-24 - Report Export (Print, CSV, PDF)

### Completed work

Implemented client-side report export for all three export formats:

- created `export-utils.ts` with pure-function CSV generation. The CSV includes all report sections: metadata, severity breakdown, WCAG principles, pages crawled, detailed element-level issues, categories, and AI suggestions
- wired the ExportBar Print button to `window.print()` which opens the browser print dialog
- wired the ExportBar CSV button to `downloadCSV()` which generates a Blob and triggers a file download with a timestamped filename
- wired the ExportBar PDF button to `exportPDF()` which sets a descriptive document title and opens the browser print dialog (user selects "Save as PDF" as the destination)
- added a toast notification on CSV download that reads "CSV report downloaded"
- added `print:hidden` to the ExportBar, tab navigation, bottom spacing, and toast so they are excluded from printed output
- added `@media print` rules in `globals.css` to:
  - hide the sidebar and mobile toggle button
  - reclaim the sidebar's grid column for full-width content
  - enforce `print-color-adjust: exact` so severity badge colours and bar chart fill colours print correctly
  - prevent page breaks inside card sections
  - compact horizontal padding for paper margins

### Why this was done

The Reports page already had Print, CSV, and PDF buttons in the export bar but they were non-functional. This was identified as the next high-impact frontend-only feature in the checklist.

Report export is essential for:

- sharing scan results with stakeholders who may not have access to the dashboard
- printing accessibility audit reports for compliance documentation
- archiving scan results as portable files
- meeting the project's data and reporting requirements

### Files involved

New files:

- `frontend/src/components/reports/export-utils.ts`

Modified files:

- `frontend/src/components/reports/ExportBar.tsx`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/app/globals.css`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### CSV format

The exported CSV contains the following sections in order:

1. Report metadata (URL, date, scan mode, pages scanned, WCAG level, score, status, duration)
2. Severity breakdown (Critical, Serious, Moderate, Minor with counts and percentages)
3. WCAG principles (Perceivable, Operable, Understandable, Robust with issue counts)
4. Pages crawled (URL, status, total issues, and severity counts per page)
5. Detailed issues (page URL, issue description, severity, WCAG criteria, affected element)
6. Issues by category (category name with severity breakdown)
7. AI repair suggestions (issue title, severity, WCAG criteria, pages affected, confidence, file, line)

### Verification

- ran `npx tsc --noEmit` in `frontend/` with zero errors
- visually verified the Reports page in the browser at `http://localhost:3000/reports`
- clicked the CSV button and confirmed the toast notification appeared
- confirmed the CSV file was generated with the correct filename format and valid content

### Outcome

All three export buttons on the Reports page are now functional. CSV generates a downloadable file, Print opens the browser print dialog, and PDF opens the same dialog with a descriptive title for "Save as PDF" output.

### Next step

Connect the Reports page to real saved scan data from the backend instead of static demo data. Implement actual preference persistence. Consider implementing the scan history compare mode.

## 2026-04-24 - Scan History Compare Mode

### Completed work

Implemented the full comparison view logic for the Scan History page:

- created `ScanHistoryCompareView.tsx`, a dedicated UI component to display the delta between two selected scan runs
- added `isComparing` state to `ScanHistoryPage` to swap out the history list for the comparison view when the "Compare" button is clicked
- configured the compare view to fetch the complete issue list for both selected scans using `fetchSavedScan`
- implemented delta calculations to determine "Resolved", "New", and "Persistent" issues by comparing `rule_id` and `element` combinations across the two runs
- implemented differential metrics cards showing changes in Overall Score, Total Issues, and High Severity issues
- verified UI states for loading and error conditions (e.g. if one of the scans fails to load)
- updated `cancelCompare` to correctly reset all comparison state
- updated the `feature-checklist.md` to mark historical comparison views as complete

### Why this was done

The Scan History page already allowed users to select exactly 2 scans via the `compareMode` toggle, but clicking the final "Compare" button did nothing. A core feature of an accessibility monitoring tool is tracking progress over time. The compare mode provides a quick way to see if issues were successfully resolved or if new regressions were introduced between two specific runs.

### Files involved

New files:

- `frontend/src/components/scan-history/ScanHistoryCompareView.tsx`

Modified files:

- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- ran `npx tsc --noEmit` in `frontend/` with zero errors
- the UI cleanly transitions between the list and comparison view

### Next step

Decide whether to connect the Reports page to real backend data, implement actual LLM integration for AI repair suggestions, or build out multi-page/sitemap scanning options for the dashboard.

## 2026-04-25 - Backend-Encrypted Preferences

### Completed work

Transitioned the Preferences page from a static, non-functional UI into a fully integrated feature by implementing backend-side storage and management:

- created the AppPreferences SQLAlchemy model to store all user settings, including encryption-related fields
- added an Alembic migration (`9848b576f060_create_preferences_table.py`) to create the `app_preferences` table
- implemented a symmetric encryption utility (`backend/app/utils/encryption.py`) using cryptography's Fernet for secure API key handling
- added GET /preferences and PUT /preferences endpoints in main.py, ensuring API keys are never returned in plaintext to the frontend
- created PreferencesContext.tsx to centralize settings management
- integrated PreferencesProvider into the main application layout (layout.tsx)
- updated `frontend/src/app/(dashboard)/preferences/page.tsx` to initialize a local draft state from the PreferencesContext
- converted all preference section components (AiProviderSection, CrawlDefaultsSection, WcagStandardSection, NotificationsSection, AppearanceSection) to use controlled inputs linked to the draft state
- wired the "Save" and "Discard" actions in the SaveBar to the context's updatePreferences function

### Why this was done

The Preferences page was a placeholder UI. For the application to support customizable behaviors like AI provider selection, crawl limits, and custom appearance themes, it required a functional persistence layer. A secure Backend-Encrypted approach was selected to ensure that sensitive API keys supplied by users are securely stored and never leaked back in plaintext to the frontend.

### Files involved

New files:
- `backend/alembic/versions/9848b576f060_create_preferences_table.py`
- `backend/app/models/preferences.py`
- `backend/app/utils/encryption.py`
- `frontend/src/lib/contexts/PreferencesContext.tsx`

Modified files:
- `backend/app/main.py`
- `frontend/src/app/layout.tsx`
- `frontend/src/app/(dashboard)/preferences/page.tsx`
- `frontend/src/components/preferences/AiProviderSection.tsx`
- `frontend/src/components/preferences/CrawlDefaultsSection.tsx`
- `frontend/src/components/preferences/WcagStandardSection.tsx`
- `frontend/src/components/preferences/NotificationsSection.tsx`
- `frontend/src/components/preferences/AppearanceSection.tsx`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- Backend migrations ran successfully and the database table was created.
- Endpoints successfully get and put preferences.
- Frontend components correctly load and save draft preferences without throwing TypeScript errors.
- API keys are submitted securely, encrypted at rest, and returned to the frontend simply as a boolean flag has_api_key.

### Next step

Ensure that other components in the application (like the Scan engine or the AI repair generation) now use the active preferences fetched from the database, or implement the next missing feature.

## 2026-04-25 - Stabilization And Real Data Integration

### Completed work

Implemented the next-phase stabilization and integration tasks:

- connected `/reports` to persisted scan data using `scanId` query parameter with fallback to latest saved scan
- replaced static report rendering with mapped saved-scan data for metadata, severity breakdown, WCAG principles, pages, and categories
- updated report export utilities (CSV/PDF/Print) to export live mapped report data instead of hardcoded mock data
- added report navigation links from dashboard, issues, and scan-history views
- improved scan-history compare identity matching from `rule_id + element` to a richer key including locator context (`dom_path`/`source_hint`) and `text_preview`
- hardened score display logic in compare and reports when score is missing
- added backend danger-zone APIs:
  - `DELETE /scans` to clear saved scan history
  - `POST /preferences/reset` to reset app preferences
- removed brittle masked API-key sentinel behavior and switched to explicit preference update semantics with `clear_api_key`
- wired Preferences danger-zone UI to real backend actions
- added minimal automated quality gates:
  - backend pytest smoke tests (`backend/tests/test_api_smoke.py`)
  - GitHub Actions workflow for frontend typecheck + backend compile/smoke tests
- synchronized feature/docs status in README, architecture, checklist, and implementation log

### Why this was done

The project had strong scanning and persistence foundations but still had key gaps between implemented capabilities and user-facing behavior/documentation:

- reports were still driven by static mock data
- danger-zone actions were UI-only
- compare matching could misclassify changed issues
- documentation overstated/understated several features
- there was no baseline CI quality gate

This update closes those gaps and creates a clearer path for multi-page crawl, LLM suggestions, and deeper test coverage.

### Files involved

Key backend updates:

- `backend/app/main.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/repositories/preferences_repository.py`
- `backend/app/schemas/preferences.py`
- `backend/tests/test_api_smoke.py`

Key frontend updates:

- `frontend/src/lib/saved-scans.ts`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/components/reports/*`
- `frontend/src/components/home/OverviewPanels.tsx`
- `frontend/src/app/(dashboard)/issues/page.tsx`
- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `frontend/src/components/scan-history/ScanHistoryRow.tsx`
- `frontend/src/components/scan-history/ScanHistoryList.tsx`
- `frontend/src/components/scan-history/ScanHistoryCompareView.tsx`
- `frontend/src/lib/contexts/PreferencesContext.tsx`
- `frontend/src/components/preferences/AiProviderSection.tsx`
- `frontend/src/components/preferences/DangerZoneSection.tsx`
- `frontend/src/app/page.tsx`

CI and docs:

- `.github/workflows/quality-gate.yml`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/guides/docker-setup-guide.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- frontend typecheck command runs successfully (`npx tsc --noEmit`)
- backend compile check succeeds (`python -m compileall app`)
- backend smoke tests added for `/health`, `/scans` delete action, and `/preferences/reset`
- report page now fetches persisted scan detail and renders mapped sections from live data

### Next step

Implement multi-page crawling and queued scan execution so scan mode and crawl defaults can drive actual crawl behavior, then add a fuller backend/frontend automated test suite.

## 2026-04-26 - Multi-Page Crawl Enablement

### Completed work

Implemented the next feature slice for real multi-page scans:

- extended `POST /scan/page` to accept crawl options such as `mode`, `page_limit`, `crawl_depth`, request delay, timeout, ignore patterns, and robots/domain controls
- added synchronous bounded multi-page crawling that follows discovered internal links with depth and page-count limits
- persisted the actual scan mode and `pages_scanned` count for completed runs
- added per-issue `page_url` attribution so saved scans, issues, and reports can represent findings from more than one page
- enabled the dashboard multi-page mode selector and wired it to saved crawl preferences
- updated report page grouping so the pages tab breaks findings out by page URL instead of collapsing everything onto the root page
- added backend smoke coverage for the new multi-page request shape
- optimized synchronous multi-page mode to use fast custom HTML checks without per-issue screenshots or axe-core browser analysis

### Why this was done

The project already stored crawl defaults and scan mode metadata, but the core scan path was still effectively single-page. This update closes that gap and makes the existing preferences, history, issues, and reports flow reflect real multi-page crawl behavior while keeping synchronous crawls fast enough for the dashboard.

### Files involved

- `backend/app/main.py`
- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/alembic/versions/9848b576f061_add_page_url_to_scan_issues.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/app/page.tsx`
- `frontend/src/components/home/OverviewPanels.tsx`
- `frontend/src/components/home/ScanToolbar.tsx`
- `frontend/src/components/home/types.ts`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/lib/saved-scans.ts`

### Verification

- frontend typecheck command runs successfully (`npx tsc --noEmit`)
- backend compile check succeeds (`python -m compileall app`)
- backend smoke tests pass (`venv\Scripts\python.exe -m pytest -q tests/test_api_smoke.py`)
- live `https://www.bbc.com/news` multi-page request with a 2-page cap completes in under 1 second after the fast-crawl optimization

### Next step

Move full axe-core multi-page execution off the request thread into queued/background processing, then expand test coverage around crawl discovery, filtering, and persistence.

## 2026-04-26 - Scan Report Reliability And Issue Locator Guidance

### Completed work

Improved scan result accuracy, report wording, and issue findability:

- enforced a 5-page maximum for synchronous multi-page dashboard scans in both backend and frontend request handling
- clamped saved crawl preferences so existing values above 5 do not trigger unexpectedly large synchronous crawls
- optimized multi-page scanning to use fast custom HTML checks only, keeping full axe-core and screenshot analysis for single-page scans until background processing exists
- persisted and derived accessibility scores so saved reports no longer show `score pending` when enough issue data exists
- replaced misleading page-row `Fail` wording with `Issues found` for pages that completed but contain findings
- added report issue-card locator guidance with affected page, source position, search text, DOM path, source snippet, and text preview
- added stronger issue detail locator guidance with an affected-page link
- added affected-page locator guidance to expanded dashboard issue rows
- improved new custom-scan DOM paths for repeated elements by adding `:nth-of-type()` descriptors where useful

### Why this was done

The previous report UI could be misleading or too vague:

- pages with accessibility findings were labeled as failed even when the scan completed
- some reports showed no accessibility score because older backend persistence did not save one
- multi-page scans could crawl more pages than intended from stale preferences
- issue details often did not give the user enough information to find the exact affected link, image, or section on the original webpage

This update makes reports more accurate and makes findings more actionable for users who need to locate and fix specific elements.

### Files involved

Backend:

- `backend/app/main.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/services/page_scanner.py`
- `backend/alembic/versions/9848b576f061_add_page_url_to_scan_issues.py`

Frontend:

- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/components/preferences/CrawlDefaultsSection.tsx`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/components/reports/PagesTab.tsx`
- `frontend/src/components/issues/IssueDetailPanel.tsx`
- `frontend/src/components/home/IssueRow.tsx`
- `frontend/src/components/home/utils.ts`

Documentation:

- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- ran frontend typecheck successfully with `npx tsc --noEmit`
- ran backend compile check successfully with `python -m compileall app`
- ran backend smoke tests successfully with `venv\Scripts\python.exe -m pytest -q tests/test_api_smoke.py`
- applied the latest database migration with Alembic
- verified a live BBC multi-page scan completes with the bounded crawl behavior
- verified in the browser that reports show a numeric accessibility score instead of `score pending`
- verified in the browser that page rows show `Issues found` instead of `Fail`
- verified in the browser that report issue cards render the new `Where to find it` guidance

### Outcome

The dashboard and reports now better match user expectations: synchronous multi-page scans are bounded, reports use clearer status language, saved reports can display a meaningful score, and each issue includes practical guidance for locating the affected element on the webpage.

### Next step

Move full axe-core multi-page execution into queued/background processing, then add automated tests around report mapping and locator guidance so these user-facing details do not regress.

## 2026-05-05 - Crawl Memory Preference

### Completed work

Implemented user-controlled crawl memory for repeat multi-page scans:

- added `skip_previously_scanned_pages` to backend preferences and frontend Preferences state
- added a Crawl Defaults toggle labeled `Skip pages already scanned on the same domain`
- added `pages_skipped` to live scan responses, saved scan history, reports, and scan runs
- added a database migration for the new preference and skipped-page count
- added backend lookup logic that builds a same-domain set from previous completed scan roots, final URLs, and saved issue `page_url` values
- updated multi-page crawl discovery so previously scanned discovered internal URLs are skipped only when the preference is enabled
- kept the submitted start URL always scanable, even when it appears in prior scan history
- surfaced skipped-page counts in dashboard scan details, scan progress completion text, scan history rows, report headers, report summaries, and CSV export

### Why this was done

Repeat domain scans should not waste the limited synchronous crawl budget on internal pages the user has already scanned, but the user still needs control. This feature lets the user decide globally from Preferences whether repeat multi-page scans should focus on new internal pages or include already scanned internal pages again.

### Files involved

- `backend/app/main.py`
- `backend/app/models/preferences.py`
- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/preferences.py`
- `backend/app/schemas/scan.py`
- `backend/app/schemas/history.py`
- `backend/app/services/page_scanner.py`
- `backend/alembic/versions/9848b576f062_add_crawl_memory_preferences.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/lib/contexts/PreferencesContext.tsx`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/components/preferences/CrawlDefaultsSection.tsx`
- `frontend/src/components/home/OverviewPanels.tsx`
- `frontend/src/components/home/types.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/components/reports/ReportHeader.tsx`
- `frontend/src/components/reports/SummaryGrid.tsx`
- `frontend/src/components/reports/export-utils.ts`
- `frontend/src/components/scan-history/ScanHistoryRow.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend tests cover the preference default, skip-enabled crawl behavior, skip-disabled crawl behavior, start-URL re-scan behavior, and skipped count in the scan response
- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `venv\Scripts\python.exe -m pytest -q tests/test_api_smoke.py`
- frontend typecheck passed with `npx tsc --noEmit`
- Alembic migration file was added, but local `alembic upgrade head` could not complete because the local PostgreSQL/Docker database was not running

### Outcome

Multi-page scans now remember historical same-domain page coverage and can use the user preference to skip previously scanned discovered pages while still allowing the domain/root URL to be scanned again.

### Next step

Start the local PostgreSQL service and apply the new Alembic migration, then move full axe-core multi-page execution into queued/background processing.

## 2026-05-05 - Page-Level Report Traceability

### Completed work

Enhanced page-level visibility for scanned and skipped pages:

- added persisted `scanned_page_urls` and `skipped_page_urls` lists to scan runs
- added a database migration for scanned/skipped page URL lists
- updated live scan responses and saved scan responses to include scanned and skipped URL lists
- updated report mapping so pages with zero issues are visible as scanned/pass pages
- updated report mapping so skipped pages are visible as skipped rows
- replaced the Reports page table expansion with a selectable page list and page-specific issue panel
- added dashboard scan coverage details that list scanned and skipped URLs when available

### Why this was done

The previous report view grouped only pages that had issues, so a domain scan could hide pages with no findings and could not show which pages were skipped by crawl memory. The new view makes scan coverage explicit and lets users select a page such as `/about` to see only the issues found on that page.

### Files involved

- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/history.py`
- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/alembic/versions/9848b576f063_add_scan_page_url_lists.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/components/home/OverviewPanels.tsx`
- `frontend/src/components/home/types.ts`
- `frontend/src/components/reports/PagesTab.tsx`
- `frontend/src/lib/saved-scans.ts`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend tests were updated to assert scanned/skipped URL lists
- frontend typecheck and backend smoke checks should be run after this change

### Outcome

Reports now clearly differentiate scanned pages from skipped pages and provide granular page-specific issue visibility.

### Next step

Run the migration, then verify the report page in the browser with a repeat multi-page scan that skips at least one internal URL.

## 2026-05-05 - Issues Page Scanned-Page Filtering

### Completed work

Extended page-level traceability to the Issues page:

- added a scanned-page selector inside the Issues filters
- populated the selector from persisted `scanned_page_urls`, with an issue-page fallback for older scan records
- filtered the issue list by the selected scanned page
- updated issue rows to show the affected page path or host instead of a generic page count
- kept the scan-run selector focused on choosing the saved scan record

### Why this was done

The Issues page previously selected only a domain-level scan run and then showed all findings together. Users could not easily isolate findings for a scanned page such as `/about`. The new selector separates scan-run selection from page selection, so users can inspect issues tied to a specific scanned URL.

### Files involved

- `frontend/src/app/(dashboard)/issues/page.tsx`
- `frontend/src/components/issues/IssueFilterBar.tsx`
- `frontend/src/components/issues/IssueList.tsx`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- frontend typecheck passed with `npx tsc --noEmit`
- browser check confirmed the Issues page shows scanned page options and filters the list after page selection
- browser check confirmed the document remains bounded to the viewport while the issue/detail sections scroll internally

### Outcome

The Issues page now lists scanned pages within the selected scan run and provides page-specific issue filtering, so findings are no longer visible only at the domain level.

## 2026-05-05 - Background Multi-Page axe-core Scans

### Completed work

Implemented bounded background multi-page scanning with full axe-core analysis:

- changed multi-page `POST /scan/page` requests to create a saved scan record with `status="running"`
- added backend repository helpers to create, complete, and fail running scan records
- added a FastAPI background task that runs the multi-page crawl and updates the saved scan when complete
- enabled axe-core analysis for every crawled multi-page scan page in the background path
- kept issue screenshots disabled for background multi-page scans because screenshots are live-only and not persisted
- updated the dashboard scan hook to poll `GET /scans/{scan_id}` until the background scan completes or fails
- added running scan status support to scan history filters and rows
- updated smoke tests to verify queued multi-page scans and full-analysis multi-page options

### Why this was done

Single-page scans found more issues because they ran custom checks plus axe-core, while multi-page scans only ran fast custom HTML checks. Background processing lets multi-page scans use the same axe-core standards engine without forcing the dashboard request to stay open for the full crawl duration.

### Files involved

- `backend/app/main.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/components/home/types.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `frontend/src/components/scan-history/ScanHistoryFilterBar.tsx`
- `frontend/src/components/scan-history/ScanHistoryRow.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `pytest -q tests/test_api_smoke.py`
- frontend typecheck passed with `npx tsc --noEmit`
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Multi-page scans now run as bounded background jobs and use axe-core across crawled pages, so they should surface the broader standards-based findings previously only available in single-page mode.

### Next step

Move background scan execution from in-process FastAPI background tasks to a dedicated worker queue if scan volume or longer page limits become necessary.

## 2026-05-06 - Dedicated Scan Worker Queue

### Completed work

Moved bounded multi-page scan execution out of the API process and into a dedicated worker service:

- added `scan_runs.scan_options` so queued jobs retain crawl preferences after the request returns
- added an Alembic migration for persisted scan options
- changed Docker and Docker Compose to run a separate `scan-worker` service
- added `SCAN_EXECUTION_MODE=worker` for Docker-backed API containers
- added `app.scan_worker`, a lightweight database-backed worker loop that claims queued scan rows
- added repository support for queued scan creation and locked queued-job claiming
- changed worker-backed multi-page scans to move through `queued -> running -> complete/error`
- kept the in-process background mode as the default fallback for direct local backend runs outside Docker
- updated frontend status types and scan history UI to handle queued scans
- expanded backend smoke tests for queued worker mode and worker option reconstruction

### Why this was done

The previous implementation used FastAPI background tasks. That avoided long request blocking but still executed scan work inside the API container. A dedicated worker service gives cleaner separation between API request handling and long-running crawl/axe work, which is a better foundation for larger scans and future retries.

### Files involved

- `backend/app/main.py`
- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/scan.py`
- `backend/app/scan_worker.py`
- `backend/alembic/versions/9848b576f064_add_scan_options.py`
- `backend/tests/test_api_smoke.py`
- `docker-compose.yml`
- `docker-compose.dev.yml`
- `frontend/src/components/home/types.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `frontend/src/components/scan-history/ScanHistoryFilterBar.tsx`
- `frontend/src/components/scan-history/ScanHistoryRow.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `pytest -q tests/test_api_smoke.py`
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Docker-backed multi-page scans now use a dedicated worker queue. The API enqueues scan jobs, the worker claims and runs them, and the frontend polls queued/running scan records until completion.

### Next step

Add worker retry policy and stale-job recovery, or move to full JavaScript page rendering for SPA-heavy sites before analysis.

## 2026-05-06 - Queued Scan Polling Fix

### Completed work

Fixed the dashboard multi-page scan flow so queued worker jobs are not treated as completed scans:

- updated the dashboard scan hook to poll saved scan status when the initial response is `queued` or `running`
- added explicit progress text for queued scans waiting on the scan worker
- added a guard for malformed queued responses that do not include a `scan_id`

### Why this was done

Worker-backed multi-page scans now return `status="queued"` immediately. The dashboard previously only polled `running` scans, so it displayed a false completed state with 0 pages and 0 issues before the worker had started.

### Files involved

- `frontend/src/hooks/useDashboardScan.ts`
- `docs/tracking/implementation-log.md`

### Verification

- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

The dashboard now keeps the scan progress active while the scan is queued or running, then shows completion only after the worker has saved final results.

## 2026-05-06 - Worker Retry Recovery and Queue Controls

### Completed work

Added worker reliability and user-controlled queued-page management for bounded multi-page scans:

- added scan-run fields for worker attempts, max attempts, worker ID, lock time, heartbeat time, last worker error, current page URL, queued page URLs, and user-excluded page URLs
- added an Alembic migration for worker queue state
- updated the scan worker to recover stale `running` jobs, requeue failed jobs while attempts remain, and fail jobs after max attempts are exhausted
- added crawler queue callbacks so running scans persist current page, waiting pages, scanned pages, and skipped pages during execution
- added queue-control API routes to remove a waiting page or move a waiting page to the front of the queue
- updated the dashboard scan hook to poll active queue metadata and expose remove/prioritize actions
- added a dashboard Scan queue panel showing current page, queued pages, removed pages, and retry attempt count
- added smoke coverage for queue-control routes and crawler queue ordering/removal behavior

### Why this was done

Queued multi-page scans were reliable enough for basic background execution, but a worker crash or hung job could leave a scan stuck. The dashboard also hid the discovered crawl queue, so users could not see or influence which pages would be scanned next. The new state fields and API actions make queue progress visible and controllable while giving the worker a recovery path.

### Files involved

- `backend/app/main.py`
- `backend/app/models/scan.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/history.py`
- `backend/app/schemas/scan.py`
- `backend/app/services/page_scanner.py`
- `backend/app/scan_worker.py`
- `backend/alembic/versions/9848b576f065_add_scan_worker_queue_state.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/app/page.tsx`
- `frontend/src/components/home/QueuePanel.tsx`
- `frontend/src/components/home/types.ts`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/lib/saved-scans.ts`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `pytest -q tests/test_api_smoke.py`
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Running multi-page scans now expose the page currently being scanned and the discovered queue. Users can remove queued pages they do not want scanned or move a queued page to the front before the worker reaches it. Worker jobs now have retry and stale-job recovery metadata instead of getting stuck silently.

### Next step

Add full JavaScript page rendering for SPA-heavy sites before analysis, then expand automated frontend coverage around the queue-management UI.

## 2026-05-06 - JavaScript-Rendered Page Analysis

### Completed work

Added rendered-page analysis for full scan paths:

- changed full-analysis scans to navigate pages in Playwright before running checks
- added a rendered DOM wait step so SPA and client-hydrated content can appear before analysis
- custom checks now parse the rendered HTML from `page.content()` when rendering succeeds
- axe-core now runs against the real navigated Playwright page instead of only a sanitized `set_content()` snapshot
- screenshot capture continues to use the rendered Playwright page for single-page live responses
- kept raw HTTP HTML fetching as a fallback when Playwright rendering is unavailable or unexpectedly fails
- updated dashboard progress text to mention JavaScript rendering and rendered-content checks
- added smoke tests for rendered-page preference and raw-fetch fallback behavior

### Why this was done

Modern sites often ship sparse HTML and build the accessible DOM after JavaScript hydration or client-side data loading. The previous full-analysis path fetched raw HTML first and then loaded that HTML into Playwright, which could miss issues that only exist after real browser navigation. Rendering first makes single-page and worker-backed multi-page scans better match what users actually see.

### Files involved

- `backend/app/services/page_scanner.py`
- `backend/tests/test_api_smoke.py`
- `frontend/src/hooks/useDashboardScan.ts`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `pytest -q tests/test_api_smoke.py`

### Outcome

Full-analysis scan paths now prefer real JavaScript-rendered page content and still retain the older raw HTML fetch path as a fallback. This should improve scan accuracy on SPA-heavy and hydrated pages.

### Next step

Add fuller automated backend/frontend test coverage, especially browser-level coverage for rendered scans and dashboard queue controls.

## 2026-05-06 - JavaScript Rendering Manual Test Page

### Completed work

Added a deterministic manual test route for rendered-page scan validation:

- added `GET /test/page-js-rendered`
- the route serves clean initial HTML and injects accessibility issues after JavaScript runs
- added smoke coverage to confirm the route is available
- documented the frontend manual test URL in the README

### Verification

- backend compile check passed with `python -m compileall app`
- backend smoke tests passed with `pytest -q tests/test_api_smoke.py`
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

The rendered-analysis feature can now be tested from the frontend by scanning `http://localhost:8000/test/page-js-rendered` and checking that dynamically injected issues are reported.

## 2026-05-06 - Expanded Backend Automated Test Suite

### Completed work

Expanded backend automated coverage beyond the original API smoke file:

- added scanner unit tests for custom rule detection, discovered URL filtering, queue-control ordering, crawl-memory skipping, and issue page attribution
- added repository unit tests using in-memory SQLite for score calculation, queued-page removal, queued-page prioritization, queue progress preservation, and stale-job recovery
- updated CI to run the full backend `tests` directory instead of only `tests/test_api_smoke.py`
- documented backend and frontend verification commands in the README
- marked the backend automated test suite complete in the feature checklist

### Why this was done

The backend now has several critical behaviors that are not visible from a basic health/API smoke test: rendered-page scanner behavior, crawl queue edits, retry recovery, scoring, and crawl-memory filtering. These tests make regressions easier to catch before manual browser testing.

### Files involved

- `.github/workflows/quality-gate.yml`
- `backend/tests/test_page_scanner_unit.py`
- `backend/tests/test_scan_repository_unit.py`
- `README.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`25 passed`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

The backend now has automated tests covering API smoke flows, scanner units, and repository state transitions. CI runs the full backend test directory, so new backend tests are included automatically.

### Next step

Add a full automated frontend test suite for dashboard queue controls, report page grouping, and scan-state rendering.

## 2026-05-06 - Login, Sign-Up, and Stored User Records

### Completed work

Added first-party authentication with persisted user/session records:

- added `users` and `user_sessions` SQLAlchemy models
- added Alembic migration `9848b576f066_add_auth_tables.py`
- added PBKDF2-SHA256 password hashing and verification helpers
- added signed JWT access token generation and hashed JWT `jti` storage before database persistence
- added auth repository functions for creating users, creating sessions, resolving bearer tokens, and revoking sessions
- added `POST /auth/signup`, `POST /auth/login`, `GET /auth/me`, and `POST /auth/logout`
- added frontend auth API helpers and an `AuthProvider`
- added `/login` and `/signup` pages
- added a dashboard client-side route guard for anonymous users
- added sidebar user identity and logout control
- added backend tests for auth persistence, password verification, session revocation, and auth API flows

### Why this was done

The app now needs real user records so future scan history, preferences, reports, and repair workflows can be tied to an account instead of being global-only. This implementation stores users and sessions first while keeping existing scan APIs backward-compatible.

### Files involved

- `backend/app/main.py`
- `backend/app/models/auth.py`
- `backend/app/repositories/auth_repository.py`
- `backend/app/schemas/auth.py`
- `backend/app/services/auth_service.py`
- `backend/alembic/env.py`
- `backend/alembic/versions/9848b576f066_add_auth_tables.py`
- `backend/tests/test_api_smoke.py`
- `backend/tests/test_auth_unit.py`
- `frontend/src/app/layout.tsx`
- `frontend/src/app/login/page.tsx`
- `frontend/src/app/signup/page.tsx`
- `frontend/src/components/auth/AuthCard.tsx`
- `frontend/src/components/dashboard/DashboardShell.tsx`
- `frontend/src/lib/auth.ts`
- `frontend/src/lib/contexts/AuthContext.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`30 passed`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Users can now sign up, log in, stay authenticated through a signed JWT bearer token, and log out. User records and session records are stored in PostgreSQL after running the latest migration; the session table stores a hash of the JWT `jti` so logout/revocation remains possible without storing raw tokens.

### Next step

Scope saved scans and preferences by authenticated user so each account sees only its own audit history and settings.

## 2026-05-07 - Production Auth Migration Startup Fix

### Completed work

Fixed the production startup guidance after sign-up/login failed with `relation "users" does not exist`:

- updated `backend/start.sh` to respect the hosted platform `PORT` environment variable while still running `alembic upgrade head`
- corrected the Render Docker command guidance so production starts through `/app/start.sh`
- documented that direct `uvicorn ...` startup skips Alembic migrations and can leave auth tables missing

### Why this was done

The auth migration exists, but the documented Render Docker command overrode the Dockerfile `CMD`. That bypassed `backend/start.sh`, so production could boot the API without creating the new `users` and `user_sessions` tables.

### Files involved

- `backend/start.sh`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`

### Outcome

Production deployments should now keep the migration-running entrypoint. After redeploying the backend with the corrected command, Alembic will create the auth tables before sign-up and login requests reach the database.

### Next step

Redeploy the backend service and confirm the Render logs show `Running upgrade ... 9848b576f066` or `alembic upgrade head` completing before Uvicorn starts.

## 2026-05-09 - User-Scoped Scans and Preferences

### Completed work

Scoped saved audit data to the authenticated account:

- added a migration that links `scan_runs` and `app_preferences` to `users`
- saved new single-page scans, failed scans, and queued multi-page jobs with the current user's ID
- filtered scan history, scan detail, queue-control, clear-history, and crawl-memory lookups by the current user
- changed preferences from one global row to one row per authenticated user
- required bearer-token authentication for scan creation, saved scans, queue controls, scan-history clearing, and preferences
- updated frontend scan, history, reports, issues, compare, queue-control, danger-zone, and preferences requests to send the logged-in user's token
- added repository coverage that verifies users cannot read or modify another user's scan rows

### Why this was done

Authentication was already implemented, but scan history and preferences were still effectively global. This change makes each user's audit history, crawl memory, and settings private to that account.

### Files involved

- `backend/app/main.py`
- `backend/app/models/scan.py`
- `backend/app/models/preferences.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/repositories/preferences_repository.py`
- `backend/alembic/versions/9848b576f067_scope_data_by_user.py`
- `backend/tests/test_api_smoke.py`
- `backend/tests/test_scan_repository_unit.py`
- `frontend/src/lib/api.ts`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/lib/contexts/PreferencesContext.tsx`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/app/(dashboard)/issues/page.tsx`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/app/(dashboard)/scan-history/page.tsx`
- `frontend/src/components/scan-history/ScanHistoryCompareView.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`33 passed`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

New scans, scan history, reports, queue edits, crawl-memory lookup, danger-zone history clearing, and preferences now operate against the authenticated user's data. A scan ID from another account returns as not found through the user-scoped detail and queue-control paths.

### Next step

Add a full automated frontend test suite for dashboard queue controls, report page grouping, and scan-state rendering.

## 2026-05-09 - Frontend Automated Test Suite

### Completed work

Added a frontend test gate for the core dashboard/report surfaces:

- installed Vitest, jsdom, Vite React plugin, and Testing Library dependencies
- added `npm test` and `npm run test:watch` frontend scripts
- added shared Vitest setup and saved-scan fixtures
- covered scan-state rendering through `ProgressPanel`
- covered dashboard queue visibility, first-page prioritization disabling, remove action, and prioritize action through `QueuePanel`
- covered report mapping from saved scan detail into page-level report rows
- covered `PagesTab` rendering for scanned pages, issue pages, skipped pages, and empty page data
- added `npm test` to the GitHub Actions frontend quality gate

### Why this was done

The backend already had a full pytest suite, but the frontend only had a TypeScript smoke gate. These tests cover the highest-risk UI contracts around queued scans, report grouping, and scan-state rendering without requiring a full browser server in CI.

### Files involved

- `.github/workflows/quality-gate.yml`
- `frontend/package.json`
- `frontend/package-lock.json`
- `frontend/vitest.config.mts`
- `frontend/src/test/setup.ts`
- `frontend/src/test/saved-scan-fixtures.ts`
- `frontend/src/components/home/ProgressPanel.test.tsx`
- `frontend/src/components/home/QueuePanel.test.tsx`
- `frontend/src/components/reports/PagesTab.test.tsx`
- `frontend/src/lib/saved-scans.test.ts`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- frontend test suite passed with `npm test` (`4 passed`, `7 tests`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

The frontend now has an automated test suite in addition to TypeScript checking, and CI will run both before accepting frontend changes.

### Next step

Add formal deployment verification evidence for the hosted frontend and backend, or start the generative AI repair-suggestion feature.

## 2026-05-09 - Grouped AI Repair Suggestions

### Completed work

Implemented the first generative AI repair-suggestion workflow:

- added a `repair_suggestions` table with user, scan, and group ownership fields
- added grouped issue-pattern APIs for saved scans
- grouped similar issues by rule, severity, message, recommendation, WCAG criteria, and detection source so repeated page/DOM instances share one suggestion
- added an OpenAI Responses API generation service that requests structured repair-suggestion JSON
- persisted generated suggestions and returned saved suggestions on repeat requests
- wired the Reports AI tab to load groups, show representative examples, generate one suggestion per group, and display the saved result
- added backend tests for grouping, persistence, scoped endpoints, and cached suggestion reuse
- added a frontend test for loading groups and generating a saved suggestion

### Why this was done

Repeated accessibility failures, such as missing image alt text across many pages, should not require one AI call per individual issue. The new flow lets the user generate one reusable suggestion for the repeated pattern and stores it under that user's scan.

### Files involved

- `backend/app/models/repair_suggestion.py`
- `backend/app/repositories/repair_suggestion_repository.py`
- `backend/app/schemas/repair_suggestion.py`
- `backend/app/services/repair_suggestion_service.py`
- `backend/app/main.py`
- `backend/alembic/env.py`
- `backend/alembic/versions/9848b576f068_create_repair_suggestions.py`
- `backend/tests/test_api_smoke.py`
- `backend/tests/test_repair_suggestion_repository_unit.py`
- `frontend/src/lib/saved-scans.ts`
- `frontend/src/app/(dashboard)/reports/page.tsx`
- `frontend/src/components/reports/AiSuggestionsTab.tsx`
- `frontend/src/components/reports/AiSuggestionsTab.test.tsx`
- `README.md`
- `docs/architecture/system-architecture.md`
- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`37 passed`)
- frontend test suite passed with `npm test -- --run` (`5 passed`, `9 tests`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

The Reports page now supports grouped AI repair suggestions backed by persisted user-owned data. Users with an API key in Preferences can generate a suggestion once for a repeated issue pattern and revisit the saved suggestion later.

### Next step

Add a regeneration option or export-all patch workflow for grouped suggestions.

## 2026-05-09 - Scan Worker Startup Fix

### Completed work

Fixed a multi-page scan startup failure where jobs stayed queued with "Waiting for the scan worker to claim this job."

- traced the failure to the `scan-worker` container exiting during queued-job claim
- found SQLAlchemy could not resolve `scan_runs.user_id` because the isolated worker process imported `ScanRun` without registering the `User` model
- imported the auth model in `backend/app/scan_worker.py` so the `users` table is present in SQLAlchemy metadata
- added a regression test that imports `app.scan_worker` in a fresh Python process and confirms the `users` table is registered
- restarted the dev `scan-worker` service and confirmed it claimed and completed the previously stuck scan job

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`38 passed`)
- `docker compose -f docker-compose.dev.yml ps scan-worker` showed the worker running
- scan-worker logs showed `claimed scan job 27c6dbc4-a02d-431d-a20a-dd43ebf2ad12` and `completed scan job 27c6dbc4-a02d-431d-a20a-dd43ebf2ad12`

### Outcome

Queued multi-page scans can now be claimed by the dedicated scan-worker process again.

## 2026-05-11 - DeepSeek Repair Suggestion Provider

### Completed work

Added DeepSeek as a working provider for grouped AI repair suggestions:

- added a DeepSeek provider path in `backend/app/services/repair_suggestion_service.py`
- used DeepSeek Chat Completions at `https://api.deepseek.com/chat/completions`
- enabled DeepSeek JSON mode with `response_format: {"type": "json_object"}`
- normalized provider/model combinations so selecting DeepSeek with an older OpenAI model falls back to `deepseek-v4-flash`
- updated the Preferences UI to offer current DeepSeek models first: `deepseek-v4-flash` and `deepseek-v4-pro`
- kept legacy `deepseek-chat` and `deepseek-reasoner` visible for existing keys/workflows
- added backend unit tests for DeepSeek payload shape and provider/model fallback

### Verification

- backend compile check passed with `python -m compileall app`
- backend test suite passed with `pytest -q tests` (`41 passed`)
- frontend test suite passed with `npm test -- --run` (`5 passed`, `9 tests`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Users can now select DeepSeek in Preferences, save a DeepSeek API key, choose a DeepSeek model, and generate grouped repair suggestions from Reports.

## 2026-05-12 - Auth.js Frontend Session Integration

### Completed work

Replaced the frontend-owned localStorage auth token flow with Auth.js credentials sessions while keeping the existing FastAPI user/session APIs as the backend source of truth.

- added `next-auth` to the frontend package
- added the Auth.js route handler at `frontend/src/app/api/auth/[...nextauth]/route.ts`
- delegated login and sign-up credentials to `POST /auth/login` and `POST /auth/signup`
- stored the backend bearer token inside the Auth.js JWT session for existing backend API calls
- updated the shared auth context and dashboard logout flow to use Auth.js session state
- added Auth.js middleware protection for dashboard routes
- documented frontend auth environment variables

### Verification

- frontend typecheck passed with `npx tsc --noEmit`
- frontend production build passed with `npm run build`

### Outcome

The browser-facing authentication layer now uses Auth.js, and the backend still enforces authorization with its signed JWT plus persisted session records.

## 2026-05-22 - Worker-Backed Single-Page Scan Execution

### Completed work

Moved production worker-mode single-page scans off the web request path:

- updated `POST /scan/page` so `SCAN_EXECUTION_MODE=worker` queues both single-page and multi-page scans
- kept direct local single-page scans synchronous when worker mode is not enabled
- reused the existing scan-worker polling contract for queued single-page scans
- updated dashboard progress/error copy so queued worker scans are not described as multi-page-only
- added backend regression coverage for worker-mode single-page scan enqueueing
- updated project docs to describe the Render web-service plus scan-worker deployment requirement

### Verification

- backend compile check passed with `python -m compileall app`
- focused backend smoke tests passed with `pytest -q tests/test_api_smoke.py` (`20 passed`)
- frontend typecheck passed with `npx tsc --noEmit`

### Outcome

Production-style deployments can keep Playwright/Chromium work in the scan-worker process instead of blocking the Render web service. This is intended to prevent heavy single-page scans from causing web health-check timeouts and request disconnects.

## 2026-05-29 - Public Marketing Landing Page

### Completed work

Added the public AccessAudit home landing page and moved the authenticated dashboard home to `/dashboard`:

- implemented the marketing route group at `frontend/src/app/(marketing)/page.tsx`
- added reusable `SiteHeader` and `SiteFooter` components with public navigation, mobile menu state, and scroll shadow behavior
- split the landing page into Hero, TrustStrip, Features, HowItWorks, AccessibilityBand, and FinalCta components
- added central marketing tokens for brand shades, surface colors, spacing, shadows, preview width, and landing typography
- added `/register` as the public signup route used by marketing CTAs
- removed `/` from the Auth.js middleware matcher and protected `/dashboard` instead

### Verification

- frontend typecheck passed with `npx tsc --noEmit`
- frontend production build passed with `npm run build`
- Playwright/Chrome screenshots were captured for the HTML reference and implementation at desktop `1440x1200` and mobile `390x1000`

### Outcome

Unauthenticated visitors now see a public AccessAudit landing page at `/`, while signed-in users continue to use the guarded dashboard at `/dashboard`.

## 2026-05-30 - Public Auth Pages (Login / Register)

### Completed work

Added a shared public auth route group with pixel-faithful Login and Register pages reimplemented from the `accessaudit_auth.html` reference as React/Next + Tailwind (no ported CSS):

- added `frontend/src/app/(auth)/layout.tsx` with the left teal brand panel (logo, headline, 3 trust points, footer) that collapses to a slim header at <=860px, plus the shared "Back to home" link and segmented control
- added `frontend/src/app/(auth)/login/page.tsx` and `register/page.tsx` as client pages with controlled inputs and no-op stubbed submit handlers (no real auth wiring)
- added auth components: `AuthSegmentedControl` (Next `<Link>`s with route-based active state and `aria-current="page"`), `GoogleButton` (UI-only, inline multicolour brand "G"), `PasswordField` (show/hide toggle), `PasswordStrengthMeter` (token-driven 3-segment meter)
- added shadcn `ui/label.tsx` and `ui/checkbox.tsx` primitives (existing `radix-ui` dependency; no new deps)
- added `lib/types/auth.ts` (`LoginInput`, `RegisterInput`)
- registered central tokens/utilities in `globals.css`: `--container-auth-card`, `--container-auth-copy`, `--grid-template-columns-auth`, `--breakpoint-auth` (860px), `--shadow-logo`, and `auth-brand-panel`/`auth-brand-glow`/`auth-brand-dots` decorative classes
- removed the old `/login` and `/register` AuthCard routes that collided with the new group (the separate `/signup` route still uses `AuthCard`)

### Verification

- frontend typecheck and lint passed via `npx next build` ("Compiled successfully", "Linting and checking validity of types")
- production build passed; `/login` and `/register` prerender as static routes
- confirmed all custom tokens/utilities emit CSS in the built stylesheet, including the `auth:` responsive variant under `@media (min-width:53.75rem)`

### Outcome

Unauthenticated visitors get a consistent, accessible Login/Register experience sharing one brand-panel layout, styled entirely with Tailwind token utilities (no hex, no arbitrary values, no inline styles).

## 2026-05-30 - Public About Page

### Completed work

Added the public `/about` marketing page inside the existing `(marketing)` route group:

- implemented `frontend/src/app/(marketing)/about/page.tsx` with page metadata, rendered inside the shared marketing layout (no `DashboardShell`)
- added section components under `frontend/src/components/marketing/about/`: `AboutHero`, `ProblemStats`, `MissionProse`, `Principles`, `StoryBand`
- reused the shared `SiteHeader`, `SiteFooter`, `Reveal`, `SectionHeading`, and `FinalCta` components
- reused central marketing utilities (`marketing-wrap`, `marketing-section-pad`, `marketing-hero-mesh`, `marketing-hero-fade`, `marketing-band-card`) so all styling stays Tailwind-only with no hex, arbitrary values, or inline styles
- isolated the origin-story copy inside `StoryBand` and the statistic figures inside `ProblemStats`, with a code comment flagging the stats as illustrative pending source verification before public launch
- updated `SiteHeader` to mark the active route link with `aria-current="page"` and an active text style, and pointed the home-anchor nav/footer links at `/#features` and `/#how` so they work cross-page; `About` now links to `/about`

### Verification

- frontend typecheck passed with `npx tsc --noEmit`
- frontend production build passed with `npm run build` (`/about` prerendered as static content)
- Playwright reduced-motion screenshots captured at 1440, 900, and 560 px confirmed pixel-faithful layout against the HTML reference and correct responsive collapse

### Outcome

Visitors can reach a public About page at `/about` describing the problem, mission, guiding principles, and origin story, with the shared header showing the active About state.

### Next step

Replace the illustrative ProblemStats figures with source-verified statistics and live citation links before public launch.

## 2026-05-30 - Functional Auth Wiring (credentials, remember-me, Google + reset scaffolds)

### Completed work

Made the public Login/Register pages fully interactive and added scaffolds for the two flows that had no existing backend (Google OAuth and password reset):

Frontend
- login/register now submit through `useAuth()` (Auth.js credentials), with client-side validation, inline accessible error/success alerts (`AuthAlert`, role=alert/status), loading + disabled button states to prevent double submit, and post-auth redirect to `/dashboard`
- "Remember me" is threaded credentials -> Auth.js (`remember` flag); session lifetime is capped at the backend 7-day token TTL when remembered, otherwise a short 12h logical lifetime enforced in the jwt/session callbacks
- register gates "Create account" behind the required Terms/Privacy checkbox and auto-logs-in the new account
- `GoogleButton` triggers the Auth.js Google provider; added `signInWithGoogle` to `AuthContext`
- new `(auth)` pages `/forgot-password` and `/reset-password` (token from query, `Suspense`-wrapped `useSearchParams`)
- `auth-options.ts` adds an env-gated `GoogleProvider` and exchanges the Google-verified profile for a backend session token via `POST /auth/google` (using the shared `OAUTH_PROXY_SECRET`); without the token exchange the app's bearer-token API contract would break
- added `lib/auth.ts` helpers `requestPasswordReset` / `resetPassword`; extended next-auth type augmentation

Backend
- `POST /auth/google` (create-or-link a passwordless account, mint a session token; guarded by `OAUTH_PROXY_SECRET`)
- `POST /auth/forgot-password` (generic response to avoid email enumeration; issues a single-use reset token; reset-link logging is local-dev only behind `PASSWORD_RESET_LOG_LINKS=true` - email delivery is a TODO)
- `POST /auth/reset-password` (validates the token, updates the password, and invalidates remaining unused reset tokens for the user)
- new `password_reset_tokens` table (model + alembic `9848b576f071`), repository helpers (`get_or_create_oauth_user`, reset-token CRUD, `update_user_password`), and service helpers (`unusable_password_hash`, `generate_reset_token`)
- wired optional `GOOGLE_CLIENT_ID/SECRET`, `OAUTH_PROXY_SECRET`, `FRONTEND_BASE_URL` env into both compose files and the frontend `.env.example`

### Verification

- frontend production build passed with `npx next build` (routes `/login`, `/register`, `/forgot-password`, `/reset-password` all generated)
- backend compiled with `compileall`; `app.main` imports cleanly
- `pytest tests/test_api_smoke.py tests/test_auth_unit.py` -> 27 passed, including new smoke tests for `/auth/google` (secret enforcement + token mint) and the forgot/reset flow (no email enumeration, token consume, password update)

### Outcome

Email/password login and registration are production-ready against the existing backend. Google sign-in and password reset are coherent end-to-end scaffolds: they compile, are tested, and need only real Google credentials and a transactional-email integration to go live.

### Follow-ups (not yet wired)
- send the password-reset link by email instead of relying on local-only log output
- supply real `GOOGLE_CLIENT_ID/SECRET` + `OAUTH_PROXY_SECRET` and finish Google account-linking policy
- run `alembic upgrade head` to create `password_reset_tokens` in each environment

## 2026-06-17 - Password Reset Token Safety and Logging Guard

### Completed work

Tightened the password reset scaffold so reset links are safer before email delivery is implemented:

- added repository support to invalidate all unused password reset tokens for a user with one shared consumed timestamp
- updated `/auth/forgot-password` so requesting a new reset link invalidates older unused links before storing the new token
- updated `/auth/reset-password` so a successful password change invalidates every remaining unused reset token for that user
- changed reset-link console output to require `PASSWORD_RESET_LOG_LINKS=true`; the default is no reset-link logging
- added `PASSWORD_RESET_LOG_LINKS: ${PASSWORD_RESET_LOG_LINKS:-false}` to both Compose backend services
- updated README, architecture, and checklist documentation with the new reset-token lifecycle and local-only logging flag

### Verification

- `pytest -q tests/test_auth_unit.py tests/test_api_smoke.py` -> 30 passed
- `pytest -q` -> 55 passed
- `python -m compileall app` -> passed after rerunning outside the sandbox because the sandbox could not write `.pyc` files
- `git diff --check` -> passed, with line-ending warnings only

### Manual setup

For local password-reset testing before transactional email is wired, set `PASSWORD_RESET_LOG_LINKS=true` in an uncommitted local `.env` and confirm `FRONTEND_BASE_URL` points to the frontend URL. Keep `PASSWORD_RESET_LOG_LINKS` unset or `false` in shared and production environments.

### Follow-up

Wire transactional email delivery for password reset links so local-only log output is no longer needed.

## 2026-07-12 - Scan Performance Overhaul (Browser Reuse, Screenshot Pipeline, Streaming Partial Results)

### Why

Production scans (single and multi-page) felt very slow. Profiling the scan path found four compounding bottlenecks: a fresh Chromium launch for every page, per-issue screenshots each followed by a blocking Cloudinary upload, long fixed render waits, and results only becoming visible after the entire job finished. The worker also polled for new jobs every 2 seconds and ran as a single fixed-name container that could not scale.

### Completed work

Backend (`backend/app/services/page_scanner.py`)
- new `BrowserSession` class: one lazily-launched Playwright Chromium instance shared by every page in a scan job; each page gets a fresh browser context; the browser relaunches on the next page if it crashes; `scan_page` owns and closes the session
- `_scan_rendered_page` and `_run_playwright_analysis` accept the shared session instead of launching their own browser per page
- new screenshot pipeline `_attach_issue_screenshots`: captures one screenshot per unique element selector (issues sharing a selector - or the viewport fallback - share a capture), then uploads unique captures concurrently in a `ThreadPoolExecutor` instead of blocking the browser loop per issue; replaces `_capture_issue_screenshot`
- trimmed render waits: `networkidle` ceiling 5s -> 3s and settle wait up to 1.5s -> up to 0.6s for navigated pages; the fixed 1200ms `set_content` settle became a load-state wait (max 2s) + 200ms
- `CrawlQueueState` now carries the cumulative issues found so far, published after each scanned page

Backend (`backend/app/repositories/scan_repository.py`, `backend/app/scan_worker.py`, `backend/app/main.py`)
- `update_scan_progress` accepts `issues=` and persists partial per-page issue records plus live summary counts using replace-style writes (`_replace_scan_issue_records`), so repeat publishes and worker retries never duplicate records
- `complete_running_scan` uses the same replace helper for the final authoritative write
- both queue-control `publish` callbacks (worker mode and in-process background mode) pass the streamed issues through
- default worker poll interval lowered from 2.0s to 0.5s

Frontend (`frontend/src/hooks/useDashboardScan.ts`)
- while polling a queued/running scan, partial issues and summary counts now stream into the dashboard result view instead of waiting for completion, and the progress text shows a live "N issues found so far" count

Deployment (`docker-compose.yml`, `docker-compose.dev.yml`)
- scan-worker `container_name` removed and `deploy.replicas: ${SCAN_WORKER_REPLICAS:-1}` added so workers scale horizontally (`docker compose up --scale scan-worker=N`); safe because job claiming uses `FOR UPDATE SKIP LOCKED`
- poll interval is env-driven with the new 0.5s default in both compose files

### Verification

- TDD: 8 new failing tests written first (browser-session reuse, screenshot dedupe/concurrent upload, queue-state issues, partial-issue persistence, complete-scan replace semantics, worker publish, poll default, frontend streaming), then implementation
- backend: `python -m compileall app` passed; `pytest -q tests` -> 62 passed
- frontend: `npx tsc --noEmit` clean; `npx vitest run` -> 12 passed; `npm run build` succeeded
- end-to-end with real Chromium against a local 3-page test site: multi-page crawl scanned 3 pages in 4.3s with exactly 1 browser launch (previously 3 launches); single-page scan produced 13 issues, all with screenshots, including 7 axe-core issues

### Next step

Optional follow-ups: bounded intra-crawl page concurrency (async Playwright), capping screenshots per page for very issue-dense sites, and moving from DB polling to a Redis-backed queue if job volume grows.

## 2026-11-02 - Branch Reconciliation (master merged into fullstack-dev)

### Completed work

- merged `master` into `fullstack-dev`; merged tip is `4e329f6` (`Merge branch 'master' into fullstack-dev`)
- verified the merged tree is content-identical to `master` (`git diff master` empty): Google sign-in, forgot/reset-password pages, the public `/about` page, streamed partial scan results, shared-browser scan performance work, worker replica scaling, and master's newer docs all arrived through the merge
- created safety tag `safety-pre-merge-20261102` before merging and fast-forwarded local `master` to the same tip; nothing was pushed
- confirmed the pre-merge `fullstack-dev` branch had no content that `master` lacked; the credentials-auth pages were superseded by master's superset implementation
- created `docs/tracking/feature-inventory.md` (report-ready baseline at `4e329f6`) as a reference snapshot while `feature-checklist.md` remains the status source of truth

### Why

Two divergent lines of work (public auth/about/marketing pages versus auth/scan-performance work) needed a single coherent tree before final-report evidence could be collected. Merging into `fullstack-dev` preserved both histories while making the local tree exactly match `master`, so every later feature, test, and document update references one tip.

### Files changed

- repository branch state only (merge commit `4e329f6`); the merged tree has no content difference from `master`
- `docs/tracking/feature-inventory.md` (new inventory baseline)

### Verification

- `git log --oneline -1` -> `4e329f6 Merge branch 'master' into fullstack-dev`
- `git diff master` -> empty
- `git tag --list 'safety-*'` -> `safety-pre-merge-20261102`
- no push performed

### Next step

Close the gaps recorded in the inventory on top of the merged tree (patch-bundle export, preference-driven scans, notification preferences, scan cancel, browser E2E, frontend build gate), then re-synchronise the tracking docs.

## 2026-11-02 - Backend: Patch Bundles, Preference-Driven Scans, Notification Preferences, Scan Cancel

### Completed work

Patch-bundle export:
- added `GET /scans/{scan_id}/repair-suggestion-bundle?format=markdown|json` (bearer auth, ownership scoped); unsupported formats return 400 and another user's scan returns 404
- new `backend/app/services/repair_bundle_service.py` renders a single export envelope `{scan_id, generated_at, filename, content_type, group_count, generated_count, missing_count, content}`; markdown includes scan URL/date/status/score, full generated suggestions (title/rule/severity/affected counts and pages/provider/model/explanation/impact/fix/optional before-after code/confidence/limitations), and a "Not yet generated" section for uncovered groups; the JSON format mirrors the same data; no secrets are included
- filename pattern `accessaudit-repair-bundle-<scan8>.md|json`

Preference-driven scan execution:
- new `backend/app/services/scan_options_resolver.py` merges explicit `POST /scan/page` fields (via Pydantic `model_fields_set`) over saved `AppPreferences`, so omitted fields inherit the user's saved defaults and explicit request values always win; multi-page limits are still clamped to 5 in the dashboard flow
- resolved settings are persisted in `scan_options` for queued jobs, so the worker reconstructs exactly the same configuration
- added `wcag_standard` and `include_best_practices` to `ScanOptions` and threaded them through `page_scanner.py` into `axe_scanner.build_axe_tag_values`; WCAG preferences now map to axe `runOnly` tags: `wcag2a` base plus version A/AA tags (`wcag21a/aa`, `wcag22a/aa`), AAA selections add AAA tags, A-only selections drop every AA tag, and `best-practice` is included unless opted out; default standard is `wcag21aa` (migration `...f074` backfills stored `wcag2aa` rows and sets the new server default)

Notification preferences:
- migration `...f072` adds `notify_score_threshold_enabled` (bool, default false), `notify_score_threshold` (int, default 70, validated 0-100) and `notify_severities` (JSONB, default `["high"]`, validated against high/medium/low) to `app_preferences`
- model, request/response schemas, partial `PUT /preferences`, `GET /preferences`, and `/preferences/reset` all carry the new fields; existing `notify_on_*` toggles keep working; delivery stays frontend-side (no SMTP/email transport)

Scan cancel:
- migration `...f073` adds `scan_runs.cancel_requested_at`
- added `POST /scans/{scan_id}/cancel` (bearer auth, ownership scoped): queued scans become `cancelled` immediately with `completed_at`, `duration_seconds`, and `error_message = "Cancelled by user"`; running scans persist the cancel flag; terminal scans return 409; other users' scans return 404
- `scan_repository.py` gained `cancel_requested_at`-aware status handling (`cancelled` terminal status, `request_scan_cancel`, `is_scan_cancel_requested`, `mark_scan_cancelled`); cancelled scans are never requeued or retried, stale recovery respects the flag, and a late cancel never overwrites a completed result
- `page_scanner.py` exposes a `should_cancel` hook and raises `ScanCancelled` between pages; `scan_worker.py` checks the flag before claiming work, between pages, and after the final page, and marks the run `cancelled` with partial results preserved
- saved-scan responses expose `cancel_requested_at` and the `cancelled` status; history list filters accept it

### Why

The product promised preferences that actually drive scans, WCAG targeting that changes axe coverage, actionable grouped repair output that can leave the product, notification settings that are not decorative, and a way to stop long crawls. These were the four highest-impact gaps recorded in `feature-inventory.md`.

### Files changed

- `backend/app/main.py`
- `backend/app/models/scan.py`, `backend/app/models/preferences.py`
- `backend/app/schemas/scan.py`, `backend/app/schemas/history.py`, `backend/app/schemas/preferences.py`, `backend/app/schemas/repair_suggestion.py`
- `backend/app/repositories/scan_repository.py`
- `backend/app/services/repair_bundle_service.py`, `backend/app/services/scan_options_resolver.py`, `backend/app/services/page_scanner.py`, `backend/app/services/axe_scanner.py`
- `backend/app/scan_worker.py`
- `backend/alembic/versions/9848b576f072_add_notification_preferences.py`, `9848b576f073_add_scan_cancel_request.py`, `9848b576f074_default_wcag_standard_wcag21aa.py`
- `backend/tests/test_bundle_and_cancel_api.py`, `test_preferences_unit.py`, `test_repair_bundle_unit.py`, `test_scan_cancel_unit.py`, `test_scan_options_resolver_unit.py`, plus extensions to existing tests

### Verification

- `python -m compileall app` passed
- `python -m pytest -q tests` -> `130 passed in 7.14s` (was 62)
- Alembic chain is linear with a single head: `...f071 -> ...f072 -> ...f073 -> ...f074`
- bundle format errors, cross-user 404s, preference inheritance and override, axe tag mapping, cancel status transitions, worker cancel/retry behaviour, and notification preference round-trips are covered by the suites above

### Next step

Frontend consumes the new contracts (export UI, notification preferences, cancel UI); keep `axe_scanner.build_axe_tag_values` as the single place where a WCAG standard becomes axe tags.

## 2026-11-02 - Frontend: Export-All Patches, In-App Notifications, Scan Cancel UI

### Completed work

- enabled "Export all patches" in the Reports AI suggestions tab: fetches `GET /scans/{id}/repair-suggestion-bundle?format=markdown` with the session bearer token, downloads the returned `content` as `filename` via the new `lib/download.ts` helper, shows a loading label ("Preparing bundle..."), an inline error (`data-testid="ai-export-error"`), and a success summary of generated/missing group counts (`data-testid="ai-export-status"`); disabled when no scan or no groups
- wired the Preferences notification section to the persisted backend fields: `notify_score_threshold_enabled`, `notify_score_threshold`, and `notify_severities` now read/write through the `PreferencesContext` draft/save/reset flow instead of component-local state, while the existing `notify_on_*` toggles keep working
- added in-app terminal scan notifications: the pure policy in `lib/scan-notifications.ts` evaluates scan complete, scan failed, high-severity issues, low score (threshold enabled and `score <= threshold`), and cancelled; `components/home/ScanNotifications.tsx` renders dismissible `role="status"`/`aria-live="polite"` banners near the progress panel and respects the user's preferences
- added the dashboard cancel flow: `ScanToolbar` shows "Cancel scan" (`data-testid="cancel-scan-button"`) only while a queued/running scan exists, opens an inline "Cancel this scan?" confirmation group with "Yes, cancel scan" (`confirm-cancel-scan`) and "Keep scanning" (`dismiss-cancel-scan`), and shows a disabled "Cancelling..." state in flight
- `useDashboardScan` stops the poll timer and fake progress interval on cancel, keeps partial issues on screen, sets progress state/text to `Scan cancelled - partial results are kept below.`, disables queue actions, raises a neutral "Scan cancelled" notification, and surfaces the backend 409 as "This scan has already finished. Refresh scan history to see the final result."
- cancelled status is rendered distinctly across the UI: dashboard progress state, scan-history filter pill ("Cancelled"), history rows (`Cancelled — <date>` with no score), and the AI/report pages keep working from the preserved partial data

### Why

Users could not take the generated repair guidance out of the product, notification settings persisted without any visible effect, and long worker-backed crawls had no stop control. These changes close the last user-visible gaps recorded in `feature-inventory.md` for the current release.

### Files changed

- `frontend/src/lib/saved-scans.ts` (bundle fetch + `cancelSavedScan` + `ScanAlreadyFinishedError`), `frontend/src/lib/download.ts` (new), `frontend/src/lib/scan-notifications.ts` (new)
- `frontend/src/lib/contexts/PreferencesContext.tsx`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/components/home/ScanToolbar.tsx`, `frontend/src/components/home/ScanNotifications.tsx` (new)
- `frontend/src/components/reports/AiSuggestionsTab.tsx`
- `frontend/src/components/preferences/NotificationsSection.tsx`
- `frontend/src/components/scan-history/ScanHistoryFilterBar.tsx`, `ScanHistoryRow.tsx`
- `frontend/src/app/(dashboard)/dashboard/page.tsx`, `frontend/src/app/(dashboard)/scan-history/page.tsx`
- tests: `ScanNotifications.test.tsx`, `ScanToolbar.test.tsx`, `NotificationsSection.test.tsx`, `download.test.ts`, `scan-notifications.test.ts` (new) and updated `AiSuggestionsTab.test.tsx`, `useDashboardScan.test.tsx`

### Verification

- `npx tsc --noEmit` clean
- `npm test` -> `11 passed` test files, `41 passed` tests (was 12)
- `npm run build` succeeded (15 routes plus middleware)

### Next step

The Playwright browser E2E suite added the same day covers the cancel contract end to end; keep the labels/selectors in `ScanToolbar` and the notification banner in sync if that markup is refactored.

## 2026-11-02 - Infra: Playwright Browser E2E Suite And Frontend Production Build CI Gate

### Completed work

- added a Playwright browser E2E suite under `frontend/e2e/` with `frontend/playwright.config.ts` (chromium project, baseURL `http://127.0.0.1:3000`, `webServer: npm run build && npm run start -- --hostname 127.0.0.1 --port 3000`, `reuseExistingServer` locally, CI retries 1 / workers 1, list + HTML reporter, trace and screenshot on failure); the suite initially used `npm run dev`, but dev-server HMR recompiles during a two-test run left the second page stuck on the session-loading state, so the web server was switched to a production build, after which the full suite passed 8/8
- the suite runs with **no backend, database, scan worker, or AI provider**: network helpers (`e2e/helpers/backend.ts`, `fixtures.ts`) stub preferences, `POST /scan/page`, scan polling, and cancel with deterministic payloads; authenticated specs mint a real signed NextAuth JWT session cookie (`e2e/helpers/session.ts`) so the middleware guard and `useSession()` behave exactly as in production
- spec coverage: marketing landing page + registration form, login rendering and client-side validation, anonymous `/dashboard` -> `/login` guard redirect, authenticated dashboard scan flow with mocked issues, and scan cancel (button visible while queued/running, inline confirm, single authenticated `POST /scans/{id}/cancel`, cancelled progress/banner state, dismiss path)
- added `test:e2e` (`playwright test`) and `test:e2e:report` npm scripts; scoped the Vitest `include` to `src/**` so the Playwright specs are not collected by `npm test`
- added two CI jobs to `.github/workflows/quality-gate.yml`: `frontend-build` (placeholder `NEXT_PUBLIC_API_BASE_URL`/`AUTH_API_BASE_URL`/`AUTH_SECRET`/`NEXTAUTH_URL` + `npm run build`) and `frontend-e2e` (`playwright install --with-deps chromium`, `npm run test:e2e`, artifact upload of `frontend/playwright-report` + `frontend/playwright-results` on failure); the existing typecheck and backend jobs are unchanged

### Why

Two long-standing checklist gaps were the browser end-to-end suite and the frontend production build gate. The E2E suite exercises real Next.js routing, middleware, and client data flows without needing the full local stack, while the build gate catches production-build regressions that typechecking and jsdom tests cannot.

### Files changed

- `frontend/playwright.config.ts` (new)
- `frontend/e2e/helpers/env.ts`, `session.ts`, `fixtures.ts`, `backend.ts` (new)
- `frontend/e2e/landing.spec.ts`, `auth-login.spec.ts`, `auth-guard.spec.ts`, `dashboard.spec.ts`, `scan-cancel.spec.ts` (new)
- `frontend/package.json` (scripts)
- `frontend/vitest.config.mts` (`include` scoped to `src/**`)
- `.github/workflows/quality-gate.yml` (`frontend-build` and `frontend-e2e` jobs)

### Verification

- `npx playwright test --list` -> 8 tests in 5 files
- `npx playwright test` -> `8 passed (58.8s)` locally against the production-build web server (`npm run build && npm run start`); the scan-cancel spec was also re-run repeatedly (2/2 each time) to confirm the earlier dev-server flake was gone
- CI-simulated run (`CI=true`, `.env.local` removed, workflow env only) -> 8 passed
- `npx tsc --noEmit --incremental false` clean; `npm test` -> 11 files / 41 tests passed; `npm run build` -> succeeded (15 routes + middleware), also verified without `.env.local`

### Next step

Keep the two new CI jobs green on future PRs, and extend the suite when the remaining planned remediation UI lands. Playwright output folders are now listed in `.gitignore`.

## 2026-11-02 - Documentation Sync: Checklist, Log, Architecture, README

### Completed work

- `docs/tracking/feature-checklist.md`: added/flipped items for the four backend features, the three frontend flows, and the two quality items (frontend production build gate, browser E2E); refreshed the backend/frontend suite items with the current test counts (130 backend, 41 frontend)
- `docs/tracking/implementation-log.md`: added dated entries for branch reconciliation, the backend workstream, the frontend workstream, the infra workstream, and this documentation sync
- `docs/architecture/system-architecture.md`: documented the two new routes, the preference resolution + WCAG-to-axe tag mapping, the notification preference fields and in-app delivery flow, the scan cancel lifecycle, migration head `9848b576f074`, and the new E2E/CI testing structure
- root `README.md`: added the E2E commands and Chromium prerequisite, the new API routes and optional `POST /scan/page` behaviour, migration/head notes, and an updated gap list (export-all patch generation is now implemented; conversational assistant, email delivery, deployment evidence, and coverage thresholds remain)

### Why

`docs/README.md` requires tracking, architecture, and README updates whenever behavior changes. After the merge and the four workstreams the docs no longer matched the code (routes, migrations, test counts, and gaps were stale).

### Files changed

- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`
- `docs/architecture/system-architecture.md`
- `README.md`

### Verification

- cross-checked against the code at `4e329f6`: routes in `backend/app/main.py`, new services, migrations `...f072`/`...f073`/`...f074`, and frontend export/cancel/notification components
- re-ran the evidence commands: `pytest -q tests` -> `130 passed`; `npm test` -> 41 passed; `npx playwright test` -> 8 passed; `npx tsc --noEmit` clean; `npm run build` -> 15 routes + middleware
- `git status` shows only the three tracking/architecture docs plus the root README changed by this entry

### Next step

Keep the log append-only; the Lead-owned `docs/README.md` index and `docs/tracking/feature-inventory.md` status table need their own refresh, and future entries should be added when the conversational assistant or hosted deployment verification evidence lands.

## 2026-11-03 - Performance Baseline And Benchmark Harness

### Completed work

- added a reproducible benchmark harness under `scripts/perf/`: `bench_scan.py` (scanner-level, local deterministic fixtures) and `bench_db.py` (repository-level, in-memory SQLite seeded with 200 scans × 100 issues plus a second user for scoping)
- scanner scenarios: clean page, issue-dense page with screenshots, issue-dense without screenshots, JS-rendered SPA, 5-page crawls at delay 0 and delay 250 ms, browser-unavailable raw-HTML fallback, plus later worker-mode and render-failure scenarios; 1 warm-up + 7 measured iterations (single-page) and + 5 (multi-page), medians/p90/stdev recorded
- phase instrumentation without editing application code (monkeypatched `BrowserSession`, render waits, axe run, screenshot pipeline, parse/checks, fetch) plus a cold-vs-warm process study and axe-cache cold/warm measurement
- captured machine, Python/Playwright/Chromium versions, per-iteration samples, phase shares, issue counts, and SHA-256 hashes of the JSON artifacts
- wrote the baseline report with a ranked bottleneck list: per-job browser lifecycle ≈1.7 s/scan, render waits ≈895 ms/page, screenshots ≈1.5 s on dense pages, axe CDN cold ≈294 ms, crawl-memory 797 ms/20,200 ORM rows, history N+1 45 SQL statements at limit 50, progress write amplification 5 row-writes per final issue

### Why

The scan pipeline was slow in production and local runs. Optimising without a measured baseline would have been guesswork; the harness makes the bottleneck ranking and the later before/after comparison reproducible on this machine.

### Files changed

- `scripts/perf/bench_scan.py`, `scripts/perf/bench_db.py`
- `scripts/perf/baseline.json`, `scripts/perf/db_baseline.json`, `scripts/perf/baseline_addendum.json`
- `docs/architecture/performance-baseline.md`

### Verification

- baseline medians (production per-call shape): single clean 2,783.3 ms; issue-dense + screenshots 4,279.9 ms; 5-page crawl delay 0 7,254.4 ms; delay 250 8,577.3 ms
- DB baseline: crawl-memory 797.52 ms / 2 SQL / 20,200 ORM rows; history limit 50 92.42 ms / 45 SQL; progress publish 127.19 ms / 2,500 row writes (3.0× insert amplification); axe cold fetch 294.0 ms
- scanner run 257.5 s, DB run 23.9 s; host calibration drift +3.8 % recorded

### Next step

Implement scanner/DB/API/frontend optimisations against the ranked bottlenecks, then re-run the same harness for a like-for-like comparison.

## 2026-11-03 - Scanner Engine: Worker Browser Reuse, Render Waits, Screenshot Cap, Vendored axe-core, SSRF

### Completed work

- added `browser_session` injection to `scan_page()`; `scan_worker.py` now owns one process-level `BrowserSession` (`WorkerBrowserManager`) reused across queued jobs, recreated on disconnect/browser-fatal errors, recycled after `SCAN_BROWSER_MAX_JOBS` (default 250), and closed on shutdown. `SCAN_BROWSER_REUSE_ENABLED=false` restores the old per-scan lifecycle for rollback/local direct mode
- tuned render waits: `SCAN_RENDER_IDLE_TIMEOUT_MS` (default 1500, was effectively 3000) and `SCAN_RENDER_SETTLE_MS` (default 100, was 250–600), keeping the `load` + network-idle waits so late-rendered SPA content is still captured
- capped screenshots per page with `SCAN_MAX_SCREENSHOTS` (default 10), keeping dedupe-by-selector and concurrent Cloudinary uploads
- vendored axe-core 4.10.2 as `backend/app/assets/axe.min.js` (553,283 bytes, pinned + SHA-256 recorded, Apache-2.0 notice) with `AXE_SCRIPT_PATH` override, local-first loading and CDN fallback only when the asset is unreadable; `warm_axe_cache()` runs at worker startup
- added phase timings (`browser_setup`, `goto`, `render_wait`, `page_content`, `parse`, `custom_checks`, `axe`, `merge`, `screenshots`, `session_teardown`) exposed as an optional `timings` field on the scan response; the worker logs one structured `scan_timing` JSON line per scan
- added a bounded multi-page time budget (`SCAN_MAX_SECONDS`, default 240 s) that fails cleanly between pages instead of running unbounded
- fixed the raw-HTML fallback path so axe-core actually runs (previously a swallowed `NameError` reduced fallback results to custom-check-only)
- hardened scan-target validation in `url_utils.py`: reject non-http(s)/credentialed/over-length URLs, optional private/loopback/link-local/reserved blocking via `SCAN_ALLOW_PRIVATE_TARGETS=false`, and re-validate the post-navigation/redirect final URL

### Why

The baseline ranked per-job browser setup/teardown as the dominant fixed cost (~1.7 s/scan), followed by self-imposed render waits, screenshot capture and the axe CDN fetch; the fallback axe defect and SSRF surface were reliability/security gaps found during the same inspection.

### Files changed

- `backend/app/services/page_scanner.py`, `backend/app/services/axe_scanner.py`, `backend/app/scan_worker.py`
- `backend/app/utils/url_utils.py`, `backend/app/schemas/scan.py`
- `backend/app/assets/axe.min.js`, `backend/app/assets/README.md` (new)
- `backend/tests/test_scan_perf_unit.py` (new), `backend/tests/test_scan_worker_unit.py`, `backend/tests/test_page_scanner_unit.py`

### Verification

- scanner-focused pytest tests green; the full backend suite reached 201 tests after the perf workstreams
- measured production-shape results: single clean 2,783.3 → **850.5 ms (−69.4 %)**, issue-dense + screenshots 4,279.9 → **1,584.7 ms (−63.0 %)**, 5-page crawl delay 0 7,254.4 → **4,188.8 ms (−42.3 %)**, delay 250 8,577.3 → **5,190.2 ms (−39.5 %)**
- render wait 895.6 → **618.7 ms/page**; screenshot pipeline 1,516.9 → **824.4 ms with 19 → 10 unique captures**; axe cold fetch 294.0 → **0.87 ms**; first scan in a fresh process 3,129.9 → **1,974.3 ms**
- like-for-like per-call recheck (same harness against baseline commit): clean −30.4 %, issue-dense −17.6 %, crawl delay 0 −16.5 %
- functional equivalence PASS except the two intended changes: screenshot cap (19 → 10 captures; 22 → 13 issues with an image) and the raw-HTML fallback now reporting the correct axe result set (6 → 22 issues on the dense fixture)

### Next step

Run the official before/after benchmark (perf-harness) and re-check the full backend suite; then move to DB/API optimisations.

## 2026-11-03 - DB/API Performance And Observability: Indexes, Incremental Writes, Lightweight Reads, Metrics, Rate Limiting

### Completed work

- migration `9848b576f075` adds four non-unique composite indexes: `ix_scan_runs_user_id_started_at` (history/crawl memory), `ix_scan_runs_status_started_at` (worker claim), `ix_scan_runs_status_heartbeat_at` (stale recovery) and `ix_scan_issues_scan_run_id_position` (ordered issue loads)
- rewrote `get_previously_scanned_page_urls_for_domain` to select only `requested_url`, `final_url` and `scanned_page_urls` for the user's complete scans (no issue eager-loading), keeping identical returned-set semantics
- progress persistence is now append-only: `append_scan_issue_records` inserts only the unpersisted tail of the streamed issue list (with continuing positions and updated summary counts); a retried claim clears partial rows first; the final completion write keeps the authoritative replace
- saved-scan history list batches issue-page-URL lookups into one column-only query (constant statement count, no N+1)
- `GET /scans/{scan_id}` gained `include_issues` (default true); `false` returns the same response shape with `issues: []` and skips the issue query for lightweight dashboard polling
- added env-driven PostgreSQL pool settings (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`, `DB_POOL_PRE_PING`)
- added in-process token-bucket rate limiting (`RATE_LIMIT_ENABLED`, `RATE_LIMIT_SCAN_PER_MINUTE` per user, `RATE_LIMIT_AUTH_PER_MINUTE` per client IP) returning HTTP 429 with `Retry-After`; limits are documented as per-process
- added `GET /metrics` (Prometheus text; counters `scan_requests_total`, `scan_issues_total`, `rate_limited_total`; histogram `scan_duration_seconds`; gauges `scan_queue_depth`, `scan_worker_attempts_total` refreshed from the DB at scrape time; 404 when `METRICS_ENABLED=false`) and structured slow-scan logging above `SCAN_SLOW_LOG_SECONDS` (default 10 s), including metrics hooks on terminal scan transitions

### Why

The baseline showed the crawl-memory lookup blocking a request for ~800 ms and 20,200 ORM rows, history lists issuing 45 statements, and progress publishes performing 3× insert amplification (2,500 row writes for 500 final issues) because each publish deleted and re-inserted the accumulated issue set. The dashboard also refetched full issue payloads every 2 s, and there was no abuse protection or runtime visibility.

### Files changed

- `backend/app/main.py`, `backend/app/db.py`, `backend/app/repositories/scan_repository.py`
- `backend/app/schemas/history.py`, `backend/app/schemas/scan.py`
- `backend/app/services/metrics.py` (new), `backend/app/services/rate_limit.py` (new)
- `backend/alembic/versions/9848b576f075_add_scan_performance_indexes.py`
- `backend/tests/test_perf_api_unit.py` (new), `backend/tests/test_scan_repository_unit.py`, `backend/tests/test_api_smoke.py`

### Verification

- full backend suite: **201 passed**; migration chain linear with a single head `9848b576f075`
- crawl-memory lookup **797.52 → 14.88 ms (−98.1 %)**, SQL 2 → 1, ORM rows **20,200 → 0**
- history list limit 50 **92.42 → 8.17 ms (−91.2 %)**, SQL 45 → 3; limit 10 30.70 → 5.50 ms, 12 → 3
- progress publish **127.19 → 55.66 ms (−56.2 %)**; issue-row writes **2,500 → 500 (−80 %)**; insert amplification 3.0× → 1.0×; per-publish cost flat (~11 ms) instead of growing to ~37 ms
- status-only read (`include_issues=false`) measured at **0.37 ms / 1 SQL / 1 ORM row**
- write paths (complete/save) showed +10–24 % in SQLite (absolute +1–2.4 ms) attributable to the new observability hooks; documented as the only write-path regression candidate rather than hidden

### Next step

Adopt the lightweight polling endpoint in the dashboard, validate the f075 indexes on production PostgreSQL, and move rate limiting/metrics to a shared store if the deployment scales beyond one process.

## 2026-11-03 - Frontend Lightweight Status Polling

### Completed work

- `fetchSavedScan(scanId, token, { includeIssues?: boolean })` now appends `include_issues=false` when requested while keeping the previous call signature working for existing callers
- the dashboard polling loop uses the lightweight status response (status/queue/summary) every 2 s and fetches the full scan detail only when `summary.total_issues` changes or the scan reaches a terminal state; at most one full fetch is in flight
- preserved all existing behavior: partial-issue streaming, "N issues found so far" progress text, cancel handling (`ScanCancelledError`, polling stop), terminal notifications, partial-result display, retry/limit messages and the fake progress animation
- updated the Playwright E2E scan-detail stub so it matches both `/scans/{id}` and `/scans/{id}?include_issues=false` and mirrors the contract (`issues: []` for lightweight polls, issue payload for full fetches)

### Why

A queued/running scan was polling up to 180 times with a full saved-scan payload whose issue list grows with every scanned page, so the dashboard's 2 s poll became O(issues) in payload and serialization. The backend already exposes a status-only read.

### Files changed

- `frontend/src/lib/saved-scans.ts`
- `frontend/src/hooks/useDashboardScan.ts`
- `frontend/src/hooks/useDashboardScan.test.tsx`
- `frontend/e2e/helpers/backend.ts`

### Verification

- `npx tsc --noEmit` clean; `npm test` -> **11 files / 42 tests passed**; Playwright `npx playwright test` -> **8 passed** against the production-build webServer
- backend status-only read measured at 0.37 ms / 1 SQL / 1 row (versus full detail 5.08 ms / 2 SQL / 101 rows on the 100-issue fixture)

### Next step

Optionally make the poll interval adaptive for very long scans and consider a seeded-backend E2E mode; keep the E2E stub aligned if the fetch options change again.

## 2026-11-03 - Performance Results, Verification, And Documentation Sync

### Completed work

- completed the official before/after measurement on the same machine/harness/fixtures as the baseline, including worker-mode scenarios and a controlled recheck of baseline commit `a2bc609` with the current harness to confirm like-for-like per-call deltas
- verified functional equivalence across all scenarios: issue counts, per-rule counts, severities and sources match except two intended output changes (screenshot cap and the correctly-running raw-HTML fallback)
- documented results, caveats and attribution in `performance-results.md`; the Lead/perf-harness analysis docs (`scan-performance-analysis.md`, `performance-baseline.md`) remain their source of truth
- integrated the performance work into the canonical docs: a new `Performance & Observability` checklist section plus resolved gap entries; architecture updates for browser lifecycle, all new env knobs, vendored axe loading, `include_issues`, `/metrics`, rate limiting, SSRF rules, migration head `9848b576f075`, timing fields, testing counts and remaining follow-ups; README updates for the new env variables, `/metrics`, benchmark commands/docs, migration head and performance headline table

### Why

`docs/README.md` requires tracking, architecture and README updates whenever behavior changes. After the perf workstreams the canonical docs still described the pre-optimization scan path, migration head f074, 130 backend / 41 frontend tests, and an open SSRF question.

### Files changed

- `docs/tracking/feature-checklist.md`
- `docs/tracking/implementation-log.md`
- `docs/architecture/system-architecture.md`
- `README.md`

### Verification

- authoritative numbers from `performance-results.md` §1/§10: single-page clean 2,783.3 → 850.5 ms (−69.4 %); issue-dense + screenshots 4,279.9 → 1,584.7 ms (−63.0 %); 5-page crawl delay 0 7,254.4 → 4,188.8 ms (−42.3 %); delay 250 8,577.3 → 5,190.2 ms (−39.5 %)
- crawl-memory 797.5 → 14.9 ms / 20,200 → 0 ORM rows; history limit 50 92.4 → 8.2 ms / 45 → 3 SQL; progress publish 2,500 → 500 row writes; status-only poll 0.37 ms / 1 SQL / 1 row; axe cold fetch 294.0 → 0.87 ms; functional equivalence PASS with the two documented changes
- current suites: **201 backend pytest tests** (collection re-checked), **42 frontend Vitest tests**, **8 Playwright E2E tests**; migration `9848b576f075` single head
- docs cross-checked against code at the current working tree (`a2bc609` + uncommitted perf changes); `git status` for this entry shows only the checklist, this log, the architecture document and the root README



## 2026-11-16 - Codebase responsibility refactor

**What:** Grouped backend endpoints under `app/api/`, scanner internals under `services/scanning/`, and scan history, queue and issue persistence in focused repositories. Shared the worker/background queue callbacks. Split frontend saved-scan types/API/mapping into `lib/saved-scans/` and extracted polling, progress and Issues state. Updated callers, test patches, benchmark hooks and current documentation.

**Why:** Make feature ownership and execution flow easy to find while retaining the existing frameworks, public contracts, transactions, UI and behavior. Historical entries above retain the paths that existed at their dates. Current paths and extension rules are in [code organization](../architecture/code-organization.md).

**How verified:** Backend: 234 tests passed. Frontend: 132 tests passed. TypeScript and production build passed. Chromium E2E: 16 passed. Real local scanner checks exercised rendered JavaScript, forced HTML fallback with axe/screenshots and a five-page rendered crawl. Full OpenAPI comparison was identical across 27 documented paths; 137 moved Python functions/classes matched their original syntax trees; 52 backend modules had no local import cycle. Independent review found no actionable regression. The axe checksum test now ignores checkout line-ending conversion while retaining its original expected content hash.

**Limits:** No live PostgreSQL/worker deployment, migration, production OAuth, external AI or Cloudinary integration was exercised. Existing functional/security audit findings remain open. Environment files were not opened; build/E2E used synthetic settings and intercepted environment-file reads, and Vitest disabled environment-file loading. Temporary verification files were removed. No commit, push or deployment. See [verification details](../audits/refactoring-changelog.md).

# Backend API route and helper reference

**Where to open the code:** [auth](../../backend/app/api/auth.py), [scan/history/queue/cancel](../../backend/app/api/scans.py), [repairs](../../backend/app/api/repairs.py), [preferences](../../backend/app/api/preferences.py), [system/demo/metrics](../../backend/app/api/system.py), [shared HTTP checks](../../backend/app/api/dependencies.py). `main.py` only assembles these routers and middleware.

This page follows the route functions in [backend/app/api/](../../backend/app/api/) and supporting [settings](../../backend/app/config.py) and [background jobs](../../backend/app/services/scan_jobs.py). It explains what each function accepts, which service or repository it calls, what it returns, and where ownership is checked. For the scanner internals see [Backend scanning](backend-scanning.md), [scanner and worker functions](backend-scan-functions.md), and [scan repository functions](backend-scan-repository-functions.md). Account, preference, repair and internal MCP details are also covered in [Backend data and services](backend-data-and-services.md).

## How a request reaches a route

`app = FastAPI(...)` creates the application, mounts the [MCP internal router](../../backend/app/api/mcp.py) and installs CORS middleware. FastAPI uses type annotations and [Pydantic schemas](../../backend/app/schemas/) to parse route inputs. For example, an invalid UUID or out-of-range numeric input normally results in a request-validation response before the handler runs. Most database routes receive a session from [`get_db_session`](../../backend/app/db.py); that dependency closes the session, while repository functions often perform their own commits.

**Input is checked before our own code starts.** The shared rules for text stand in [input_rules.py](../../backend/app/schemas/input_rules.py). They refuse text that PostgreSQL cannot save, such as an invisible zero character, and text that is too long. The caller gets status 422 and a sentence that says what is wrong. `describe_wrong_input` in [main.py](../../backend/app/main.py) builds this answer. It does not send the input back, as FastAPI normally does, because the input can be a password or text that cannot be written.

Successful routes shown here use the default HTTP 200 unless a handler or framework changes it. `HTTPException` values below are the cases the code explicitly handles; a database, network or unexpected exception can also propagate. User-facing scan, repair and preferences handlers authenticate before passing the user's ID to the repository. The separate MCP bridge uses a different trust flow.

### CORS and rate-limit helpers

* `get_allowed_origins()` starts with local frontend origins, adds configured frontend/extra origins, removes trailing slashes and duplicates, and returns a list. `get_allowed_origin_regex()` returns a configured regular expression or `None`. They run while CORS middleware is installed; middleware allows credentials and all methods/headers for origins it accepts. CORS controls browser cross-origin access; it is not a replacement for authentication.
* `_client_ip(request)` returns the visitor's address that our website server sent with the right secret. Otherwise it returns the socket peer host or `"unknown"`. `_enforce_rate_limit(request, *, scope, identity)` calls the [rate limiter](../../backend/app/services/rate_limit.py) and returns normally when allowed; otherwise it increments a metric and raises 429 with a `Retry-After` header. The account forms use `_client_ip`; scan submission passes the authenticated user ID. The buckets are per process.
* `_get_bearer_token(authorization)` requires a nonempty `Bearer ` value or raises 401. `_get_user_from_authorization_header(db, authorization)` calls it, then `get_user_for_token`; a missing, expired, revoked or invalid session produces 401. It returns the user model, not just an unchecked ID.

## Public diagnostic routes

| Route and function | Input, result and side effects |
| --- | --- |
| `GET /` — `read_root` | Returns a simple running message. It performs no database check. |
| `GET /health` — `health_check` | Returns a fixed status and service name. It does not check the database, scanner, worker or external providers. |
| `GET /metrics` — `metrics_endpoint` | When metrics are disabled, raises 404. Otherwise it queries global queued-run count and summed worker attempts, updates gauges and returns Prometheus text. A query error is logged and metrics are still rendered. The route is hidden from generated API documentation but has no authentication check in this function; if exposed, it reveals aggregate operational information. |
| `GET /test/page-bad` — `test_bad_page` | Returns deliberately inaccessible static HTML to exercise checks. |
| `GET /test/page-js-rendered` — `test_js_rendered_page` | Returns HTML that injects several inaccessible elements after a short JavaScript delay, useful for comparing rendered and raw analysis. |

## Authentication routes

The request shapes are defined in [auth.py](../../backend/app/schemas/auth.py). The functions call [auth_service.py](../../backend/app/services/auth_service.py) and [auth_repository.py](../../backend/app/repositories/auth_repository.py); the [account guide](backend-data-and-services.md#authentication-and-session-flow) explains the data and security model.

### `POST /auth/signup` — `signup`

Accepts name, email and password. The handler applies the auth limit, answers 503 when no email can be sent, and 409 when the address already has an account. Otherwise it saves an **unconfirmed** account, emails a link and returns `{message}`. It does not log in. If Brevo refuses the email after the account was saved, the answer is 503; the user can log in later to get a new link. Two sign-ups at the same moment can race between the check and the insert; the unique email in the database stops the second one.

### `POST /auth/verify-email` — `verify_email`

Accepts `{token, password}` and returns `{token, user}` like a login. An unknown, used or expired link gives 400, a wrong password 401. Both parts are needed: the link proves that you can read the inbox, the password proves that you made the account. A wrong password does not use the link up.

### `POST /auth/login` — `login`

Accepts email and password, normalizes the email and applies the auth limit. An unknown user or a wrong password returns 401. With the right password, an unconfirmed account gets a new link by email and the answer is 403. A confirmed account gets a session and `{token, user}`.

### `GET /auth/me` and `POST /auth/logout`

`get_current_user` requires an active bearer session and maps the user to `UserResponse` with ID, name, email and creation time. `logout` extracts a bearer token and calls `revoke_user_session`, then returns `{logged_out: true}`. Missing/malformed bearer syntax returns 401, but the route ignores the repository's boolean result, so an already invalid or revoked token with valid bearer syntax still receives that success object.

### `POST /auth/google` — `google_auth`

Accepts a trusted frontend-forwarded profile containing email, name and `google_sub`, plus the `X-OAuth-Proxy-Secret` header. Missing server configuration returns 503 and an absent/mismatched shared secret returns 401. A new account is confirmed at once, because Google checked the address. A confirmed account is reused. An unconfirmed one is [taken over safely](../guides/account-emails.md#continue-with-google). Then it creates a session and returns `{token, user}`. The route relies on the frontend's completed OAuth verification; it does not itself verify a Google token or use `google_sub` to identify the account.

### `POST /auth/forgot-password` and `/auth/reset-password`

`forgot_password` accepts email and applies the auth limit. It answers 503 when the settings do not allow any email. This check comes before the account lookup, so the answer is the same for known and unknown addresses. For a known user, the link is made and emailed **after** the answer has been sent. Extra work before the answer would make it slower only for real accounts, and that would give them away. One address gets at most 5 links an hour. Emails that failed do not count, and older links end only when a newer email was sent.

`reset_password` accepts a token and a new password, hashes the token and finds an unused, unexpired record. Missing/invalid/expired records produce 400. It stores the new password hash, ends all sessions and makes unused reset links invalid. For an unconfirmed account it does the same safe takeover as Google sign-in and confirms the address. These steps are separate commits. See [password-reset details](backend-data-and-services.md#password-reset-what-actually-happens).

## Scan submission and background helpers

### `POST /scan/page` — `scan_single_page`

The body is [`ScanPageRequest`](../../backend/app/schemas/scan.py): a required HTTP(S) URL and optional mode, limits, crawl rules, WCAG standard and timing overrides. At most 200 ignored patterns are accepted. A bearer session is required and the per-user scan limit applies. The handler loads preferences, calls `resolve_scan_settings`, optionally loads the current user's previously scanned URLs, and builds `ScanOptions`. Explicit non-null request values override preferences; although the schema accepts a page limit up to 500, the resolver caps multi-page scans at five.

In worker mode, `create_scan_job` stores a `queued` job and the handler returns its ID with empty initial results. In background mode, multi-page work is stored as `running` and scheduled with FastAPI `BackgroundTasks`. A background-mode single page calls `scan_page` in the request and saves the finished result before returning it. Job creation or final persistence errors are rolled back and returned as 500; direct URL validation `ValueError` becomes 400; direct `ScanError` keeps its status and triggers an attempt to save an error record. Asynchronous validation or scan errors appear later in the job rather than as the original response. Request schema validation occurs before this logic.

**Example flow:** a signed-in user submits a multi-page scan; the API stores its ID and options; the client polls that user's detail route; the worker or background task publishes partial queue/results and finally stores a terminal result. See the [scan guide](backend-scanning.md) for cancellation, target safety and worker limitations.

### Non-route scan helpers

`run_multi_page_scan_job(scan_id, requested_url, options)` is scheduled only for the in-process multi-page branch. It creates its own database session, calls `scan_page` with queue callbacks, honors cancellation after scanning, and calls completion. `ScanCancelled` marks cancellation; validation and scan failures are stored as failures; other exceptions cause a rollback and generic failure message. Its session closes in `finally`. This background execution is tied to the API process, unlike a durable worker queue. When the API starts again, `fail_interrupted_scans` in the same file ends the scans that the stop interrupted, with the message "The server restarted. Please scan again." FastAPI calls it once at start-up (`lifespan` in `main.py`). It does nothing in `worker` mode.

`_build_queue_control(db, scan_id)` returns callbacks that publish progress with `update_scan_progress`, retrieve queue/exclusions with `get_scan_queue_state`, and read cancellation with `is_scan_cancel_requested`. `get_scan_execution_mode()` recognizes `worker` and falls back to `background` for other values. `serialize_scan_options(options)` converts tuples/sets to JSON-compatible lists for the job row, sorting previous URLs. The worker reconstructs these options separately; the documented zero-delay discrepancy is in [the worker reference](backend-scan-functions.md).

Account emails are sent by [email_service.py](../../backend/app/services/email_service.py). The setting `EMAIL_DELIVERY` chooses between sending, printing and neither; see the [account email guide](../guides/account-emails.md).

## Scan history and queue routes

All routes in this section require a bearer session. The route supplies `current_user.id` to user-scoped repository operations; missing or another user's scan is represented as 404. See [repository functions](backend-scan-repository-functions.md) for transactions and status transitions.

* `GET /scans` — `get_scans`: accepts `limit` (1–100, default 20), nonnegative `offset`, optional status, mode, URL search `q` (at most 2048 characters), and `sort` (`newest`, `oldest`, `most` or `fewest` issues). Calls `list_saved_scans` and returns total, pagination and summary items. An unknown status, mode or order gives status 422.
* `GET /scans/{scan_id}` — `get_scan`: accepts a UUID and optional `include_issues` (default true), then calls `get_saved_scan` and `to_saved_scan_response`. False keeps the response shape with an empty issue list for polling.
* `POST /scans/{scan_id}/cancel` — `cancel_scan`: checks that the owned row is active (otherwise 409), then calls `request_scan_cancel` and returns the updated scan. Queued work is marked cancelled; running work is asked to stop at a checkpoint. The route's state check and repository write are separate operations.
* `POST /scans/{scan_id}/queue/remove` and `/queue/prioritize` — `remove_scan_queue_page` and `prioritize_scan_queue_page`: accept `{url: string}`, check that it has the form of a web address with at most 2048 characters, delegate to owner-scoped repository functions and return the scan. Removing adds an exclusion; prioritizing moves a matching queued URL to the front. A terminal job or absent queue match can be returned unchanged.
* `DELETE /scans` — `delete_scans`: calls `clear_saved_scans` for the current user and returns `{deleted_scan_runs: number}`. It deletes all that user's scan runs, including active ones, rather than a selected scan or only finished rows. Associated issue deletion depends on database foreign-key behavior.

## Repair routes

All three first authenticate and load an owned scan with `get_saved_scan`, returning 404 if unavailable. Request and response definitions are in [repair_suggestion.py](../../backend/app/schemas/repair_suggestion.py).

* `GET /scans/{scan_id}/repair-suggestion-groups` — `get_repair_suggestion_groups`: calls `list_repair_suggestion_groups` and returns a scan ID and groups, including any stored suggestion.
* `POST /scans/{scan_id}/repair-suggestion-groups/{group_key}/generate` — `generate_repair_suggestion_group`: accepts `{force: boolean}`, default false. It returns 404 for an unknown group and returns a cached suggestion unless forced. Otherwise it loads provider preferences, resolves provider/model, decrypts the saved key, returns 400 if no usable key exists, checks the per-user repair limit (429), and calls the external AI service. The database connection is given back during that call; afterwards the scan is read again, and a deleted scan gives 404. A recognized generation error becomes 502; a valid draft is saved and returned. Representative issue content can be sent to that provider. Other unexpected failures are not converted by this route's specific exception handler.
* `GET /scans/{scan_id}/repair-suggestion-bundle?format=markdown|json` — `get_repair_suggestion_bundle`: loads groups and calls `build_repair_bundle`; unsupported formats raise 400. It returns a JSON envelope with metadata and generated text, leaving the client to create a download.

## Preference routes

`get_app_preferences`, `update_app_preferences` and `reset_app_preferences` handle `GET /preferences`, `PUT /preferences`, and `POST /preferences/reset`. Each authenticates and calls the corresponding user-scoped [preferences repository](../../backend/app/repositories/preferences_repository.py). The update takes a validated [`AppPreferencesUpdate`](../../backend/app/schemas/preferences.py) and applies explicitly provided fields, with `api_key` and `clear_api_key` controlling the encrypted key. Reset replaces the row with defaults. Responses use `AppPreferencesResponse` with a `has_api_key` boolean, without returning the encrypted key. A first read can create and commit a default row. Reset also clears the saved provider key.

## Internal MCP bridge and frontend callers

[api/mcp.py](../../backend/app/api/mcp.py) mounts `/mcp/link`, `/mcp/identity`, `/mcp/scans`, `/mcp/scans/{id}` and `/mcp/scans/{id}/issues`. Linking requires both an application session and a trusted short-lived assertion; data reads resolve the assertion to a linked user and limit/paginate results. The [MCP guide](../guides/mcp-integration.md) and [backend data guide](backend-data-and-services.md#mcp-internal-bridge) explain the separate frontend-facing MCP endpoint and trust boundary.

For tracing a user action, [useDashboardScan](../../frontend/src/hooks/useDashboardScan.ts) calls scan submission, [saved-scans entry point](../../frontend/src/lib/saved-scans/index.ts) calls history, detail, queue, cancel and repair routes, [auth.ts](../../frontend/src/lib/auth.ts) and [auth-options.ts](../../frontend/src/lib/auth-options.ts) call account routes, and [PreferencesContext](../../frontend/src/lib/contexts/PreferencesContext.tsx) calls preference and history-deletion routes. Follow the actual client wrapper and page before changing a request or response contract.

## Coverage and verification limits

The route and helper definitions described here now live in `api/`, `config.py` and `services/scan_jobs.py`; source comparison verified their extraction from `main.py`. It summarizes the MCP router rather than documenting each of its helpers; refer to the linked guides and source. It does not individually verify every schema field, frontend callback, repository branch, error response, CORS deployment configuration or external provider behavior. No live API, browser, worker, database or provider was exercised for this page. Tests to inspect include [API smoke tests](../../backend/tests/test_api_smoke.py), [cancellation and bundle API tests](../../backend/tests/test_bundle_and_cancel_api.py), [authentication tests](../../backend/tests/test_auth_unit.py), and [MCP API tests](../../backend/tests/test_mcp_api.py).

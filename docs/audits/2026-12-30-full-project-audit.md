# Full project audit and fix plan (30 December 2026)

This file has three parts:

1. **What was checked** and how.
2. **Bug report**: every problem that was found, what the user sees, and why it happens.
3. **Fix plan**: how each problem is fixed, in which order, and how the fix is proved.

The last section, [Results](#results), shows what was fixed and measured.

## Words used in this file

| Word | Simple meaning |
| --- | --- |
| API | The Python server (`backend/`). It stores data and answers the website. |
| Worker | A second Python program that opens web pages in a hidden browser and scans them. |
| Chromium | The hidden browser that the worker controls. |
| axe-core | A well-known open-source tool that finds accessibility problems. |
| MCP | A standard way for an AI app, such as ChatGPT, to read data from another app. |
| Token | A signed "ticket" that proves who you are. |
| Selector | A short address of one element on a page, for example `main > button`. |
| Cold start | The delay when a sleeping server has to wake up before it can answer. |

## What was checked

- Every module in `backend/app` and `frontend/src` was read.
- All existing tests were run first. They all passed: 260 backend tests, 160 frontend tests and the type check. So the problems below are problems that the old tests could not see.
- A small local website was built to act like a real one: 300 ms of delay, a page that keeps talking to its server, Tailwind class names, hidden images and unnamed buttons. The scanner was run against it with real Chromium.

### Starting speed

| Scan (warm browser, middle value of 3 runs) | Time | Where the time went |
| --- | ---: | --- |
| Single page | 5.23 s | 2.56 s taking screenshots, 1.64 s waiting for the page to "settle" |
| 5 pages | 13.01 s | 8.21 s waiting for pages to "settle", 1.58 s loading |

The dashboard also adds up to 2 seconds more, because it only asks for the result every 2 seconds.

## Bug report

"Proof" says how the problem was confirmed. **Test** means a new automated test failed before the fix. **Measured** means it was timed. **Code** means the code can only behave this way.

### A. Scans are slow

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| A1 | High | Each page can wait about 2.6 s doing nothing. | The scanner waits until the page makes no network requests. Sites with chat, analytics or live data never stop, so the full waiting time is used. | Measured, Test |
| A2 | High | One hidden element adds 2 s to a scan. | Before a screenshot, the scanner waits up to 2 s for the element to become visible. A hidden element never does. | Measured |
| A3 | High | A multi-page scan does one thing at a time. | The next page starts loading only when the current page is completely finished, plus a fixed pause. | Measured, Test |
| A4 | High | On a server that blocks private addresses, a page with many outside links is very slow. | Every link causes a DNS lookup (turning a name into an address), even links that are thrown away a moment later. | Code, Test |
| A5 | Medium | A finished scan appears up to 2 s late. | The dashboard waits 2 s before its first check and between checks. | Code, Test |
| A6 | Medium | A mistake such as a "404 not found" address is scanned three times before the user is told. | Every failure is retried, even one that can never succeed. | Code, Test |
| A7 | High | A multi-page scan that needs more than 4 minutes loses everything and starts again, up to 3 times. | Reaching the time limit is treated as an error. | Test |
| A8 | Low | A request delay of `0` becomes 250 ms in the worker. | `0 or 250` gives `250` in Python, because `0` counts as "empty". | Test |
| A9 | Low | Pages with embedded frames wait for frames that can never answer. | axe-core is only loaded in the main page, but it still asks each frame and waits. | Code |
| A10 | Medium | The first scan after the worker starts takes 2 to 3 s longer. | The hidden browser was only opened when a scan arrived. This was found in the live run at the end. | Measured, Test |

### B. Screenshots do not show the element

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| B1 | High | A 90 × 36 button gives a 480 × 270 picture. | The crop has a forced minimum size, to show the area around the element. | Test |
| B2 | High | Multi-page scans have no screenshots at all. | Screenshots were switched off for that mode. | Test |
| B3 | High | Sometimes the picture shows a completely different part of the page. | When the element is not found, the scanner takes a picture of the middle of the screen. | Test |
| B4 | High | Elements with Tailwind class names such as `md:w-1/2` are never found. | `:` and `/` have a special meaning in selectors and were not escaped (marked as plain text). | Test |
| B5 | Medium | A cookie banner can cover the element in its picture. | The scanner does not check what is in front of the element. | Test |
| B6 | Medium | Deep elements can point to the wrong place. | Only the last 8 parts of the address were kept, so it could match an earlier element. | Test |
| B7 | Low | The page never says why there is no picture. | The interface shows nothing. | Code |

### C. Scan results are wrong

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| C1 | High | A link with no text is never reported. | axe-core finds it, but the merge step always drops axe's `link-name` result because our own check has the same name. Our check only looks for vague text such as "click here". An invalid `lang` value is lost the same way. | Test |
| C2 | High | One button inside a web component removes **all** axe-core results of that page. | For such elements axe returns a list instead of text. The code crashed and kept only our own checks. | Test |
| C3 | Medium | Invisible tracking images in `<noscript>` are reported as missing alt text. | The parser reads parts of the page that no visitor can see. | Test |
| C4 | Medium | A page without a title can pass the title check. | The `<title>` of an SVG icon was counted as the page title. | Test |

### D. MCP (ChatGPT connection) is not reliable

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| D1 | High | The AI app randomly says that you must log in again. | We need the login provider's public keys to check a ticket. When that download failed for a moment, we answered "your ticket is invalid", so the AI app threw a good login away. | Test |
| D2 | High | Random "not authorised" errors. | The website and the API run on different computers. If one clock is only 1 second ahead, the ticket looks like it comes from the future and is refused. | Test |
| D3 | High | The first request after a quiet time fails. | The API needs time to wake up. We waited 10 s once and never tried again. | Test |
| D4 | High | An account that is not linked cannot connect at all, and no reason is shown. | The connection itself was refused. AI apps show that as a general connection error, not our explanation. | Test |
| D5 | Medium | The limit of 60 requests a minute is really 30, and each request is slower than needed. | Every request first asked the API "who is this?" and then asked again for the data. Both were counted. | Test |
| D6 | Medium | On the Preferences page there is no way to unlink, and no "try again" when the status check fails. | The API supports unlinking, but there was no button. | Code |

### E. Security

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| E1 | High | After a password reset, an attacker who was already logged in stays logged in. | Old sessions were not ended. | Test |
| E2 | High | A public server can be told to scan addresses inside its own network. | Private addresses were allowed unless a setting turned them off. `robots.txt` and redirects were not checked at each step. | Test |
| E3 | Medium | A crafted login link can send the user to another website after login. | The `callbackUrl` value was used without checking it. | Test |
| E4 | High | Saved AI keys can be encrypted with a key that is public in this repository. | If `ENCRYPTION_KEY` is missing, a built-in key is used without any warning. Docker Compose did not pass the setting. | Test |
| E5 | Medium | The login limit (10 a minute) is shared by all users together. | The API sees only the website server's address, not each visitor's address. One person can block everybody. | Test |
| E6 | Low | Response time shows whether an email address has an account. | The slow password check only ran for existing users. | Test |
| E7 | Low | The password-reset address has no limit on attempts. | The limit was missing on that one endpoint. | Test |
| E8 | Medium | A scanned website can put a formula into our CSV report, and Excel runs it. | Text starting with `=`, `+`, `-` or `@` was written unchanged. | Test |
| E9 | Medium | Google login did not check that Google has verified the email address. | The `email_verified` value was ignored. | Test |
| E10 | Medium | If `AUTH_JWT_SECRET` is missing, anybody can create a valid login ticket. | A secret that is public in this repository is used without any warning. | Test |

### F. Interface and other bugs

| ID | Level | Problem | Why it happens | Proof |
| --- | --- | --- | --- | --- |
| F1 | Medium | Every login problem says "Invalid email or password", even when the server is down. | All failures were treated the same. | Test |
| F2 | Medium | You cannot log out when the API is down. | The local logout waited for the API to agree. | Test |
| F3 | High | If preferences fail to load, the page shows default values. Saving then replaces your real settings. | The load error was never shown. | Test |
| F4 | Medium | Some settings do nothing: Theme, Density, Sitemap mode, Anthropic, automatic suggestions. | They are saved but no code uses them. | Code |
| F5 | Medium | After switching AI provider, suggestions can still go to the old provider. | Two separate settings could disagree. | Test |
| F6 | Low | An empty number field makes "Save" fail without a reason. | The value `0` was sent and refused by the API. | Test |
| F7 | Medium | Comparing two scans merges the same issue on different pages into one. | The page address was not part of the comparison. | Test |
| F8 | Low | A score that is equal to the threshold is called "below". | The check used "smaller or equal". | Test |
| F9 | Low | "Alert on severity" does nothing. | The choice was saved but never read. | Test |
| F10 | Low | Database migrations stop when the database password contains `%`. | `%` has a special meaning in the settings reader that Alembic uses. | Test |
| F11 | Low | The database models do not list indexes that exist in the real database. | The migrations were changed, but the models were not. | `alembic check` |

### Reported, but a decision is needed first

These are not changed, because the right answer depends on what you want.

> **Update:** the first two points are solved in a later change. New accounts confirm their email address, and reset links are emailed. See the [account email guide](../guides/account-emails.md).

- **Same email used with a password and with Google (account linking).** Somebody can sign up with *your* email and a password before you do. If you later use "Continue with Google", you get into that same account, and the other person still knows its password. A full fix needs email confirmation at sign-up, which needs an email service.
- **Password-reset emails are not sent.** The code only creates the link. It needs an email service too.
- **`/metrics` is public.** It only shows counts, no personal data. Set `METRICS_ENABLED=false` if you do not use it.

## Fix plan

The order is: what users feel most, then reliability, then safety, then smaller bugs. Each fix follows the same steps: write a test that fails, fix the cause, see the test pass, run all tests again.

### Step 1: scan speed (A)

| ID | Fix |
| --- | --- |
| A1 | Watch the page itself. Continue when the page has loaded, nothing has been added for half a second, and no data request is still running. The old waiting time stays as the upper limit. |
| A2 | Ask the browser once whether the element is visible. If not, skip it at once. |
| A3 | Let the next page load in a second tab while the current one is analysed. The pause between requests is kept, but now runs at the same time as the analysis. `SCAN_PAGE_CONCURRENCY` sets the number of tabs. Servers with less than 1 GB of memory use one tab, because the production worker has run out of memory before. |
| A4 | First throw away links that will not be used, then look up each server name once. |
| A5 | Check after 0.5 s, then slowly increase to 2 s. |
| A6 | Do not retry errors that cannot succeed. Retry temporary ones once. |
| A7 | Keep the finished pages and complete the scan with them. |
| A8 | Only use the default when the value is missing. |
| A9 | Tell axe-core not to ask embedded frames. |
| A10 | Open the browser while the worker has nothing to do. |

### Step 2: element screenshots (B) and correct results (C)

| ID | Fix |
| --- | --- |
| B1, B3, B5 | Find the element, scroll to it, hide anything fixed in front of it, and take a picture of only its box. For plain text, crop to the words. No element means no picture. |
| B2 | Take the same pictures in multi-page scans. |
| B4, B6 | Escape special characters, and keep the full address of deep elements. |
| B7 | Show small pictures at their real size, and explain when there is none. |
| C1 | Only drop an axe result when our own check reported the same thing. |
| C2 | Understand the list form, and find elements inside web components. |
| C3, C4 | Skip `<noscript>` and `<template>`, and ignore titles inside SVG icons. |

### Step 3: MCP (D)

| ID | Fix |
| --- | --- |
| D1 | Answer "temporarily unavailable, try again" (503) when keys cannot be downloaded. Only a bad ticket gets "log in again" (401). |
| D2 | Accept a 30 second clock difference on both sides. |
| D3 | Try a read request again when the API is waking up, inside the 30 s limit of the website server. |
| D4, D5 | Let every logged-in AI app connect. The API still checks the link on **every** data request, so no data is shown without it. The tool answer explains where to link. This also removes the extra "who is this?" request. |
| D6 | Add "Unlink" and "Try again" buttons. |

### Step 4: security (E)

| ID | Fix |
| --- | --- |
| E1 | End all sessions of the user when the password changes. |
| E2 | Block private addresses by default on known hosting services. For plain downloads such as `robots.txt`, check every redirect before following it. For pages in Chromium, also check the address that really answered, and refuse the result. Local development stays the same. |
| E3 | Only allow addresses inside this website. |
| E4 | Log a clear error and pass the setting in Docker Compose. Keys saved earlier can still be read after a real key is set. |
| E5 | The website server on Vercel passes the visitor's address together with the shared secret `OAUTH_PROXY_SECRET`. Without the right secret it is ignored. Elsewhere, such as in Docker, the shared limit stays, because a visitor could invent the address there. |
| E6, E7 | Always do the password check, and add the missing limit. |
| E8 | Put `'` in front of such text, so that Excel shows it as text. |
| E9 | Refuse a Google profile whose email is not verified. |
| E10 | Log a clear warning when the API starts. |

### Step 5: interface and other bugs (F)

Each row in table F gets the direct fix. For F4 the settings stay visible but are marked "Coming soon" and cannot be changed, so nobody expects an effect.

### Step 6: check everything together

1. All backend and frontend tests, type check and production build.
2. Playwright browser tests.
3. A live run with the real website, API, worker and database: sign up, single scan, multi-page scan, screenshots, reports, preferences and logout.
4. A live MCP run with a local login provider.
5. The same speed measurement as at the start.

## Results

Every problem in tables A to F is fixed. The three points under "a decision is needed first" are not changed.

### Speed

Measured with the same small website and the same computer as at the start (middle value of 3 runs, browser already open).

| Scan | Before | After | |
| --- | ---: | ---: | --- |
| Single page | 5.23 s | **1.40 s** | 3.7 times faster |
| 5 pages | 13.01 s | **5.89 s** | 2.2 times faster, and now with 45 screenshots instead of 0 |

In the live runs, a single scan took 3 to 4 s from the click to the finished result on the dashboard, and a 5-page scan 8 to 10 s.

These numbers need two notes:

- They depend on how busy the computer is. While other heavy programs were running, the 5-page scan took 7 to 10 s. The reason is that Windows then needs about half a second to start each browser tab.
- The production worker has less than 1 GB of memory, so it uses one tab at a time. There, a multi-page scan gains from the shorter waits, but not from loading the next page early. The production server itself was not measured.

### Screenshots

The button that gave a 480 × 270 picture now gives a 90 × 37 picture of only the button. This is the same in single-page and multi-page scans.

![Screenshots before and after](images/2026-12-30-screenshots-before-after.png)

![The issue page shows only the button](images/2026-12-30-issue-page.png)

### Checks

| Check | Result |
| --- | --- |
| Backend tests | 320 passed, 14 of them with real Chromium (260 at the start) |
| Frontend tests and type check | 207 passed, no type errors (160 tests at the start) |
| Production build | Works |
| Playwright browser tests | 16 passed |
| Live run: real website, API, worker and PostgreSQL | 28 checks passed: sign-up, login errors, single and multi-page scan, screenshots, CSV report, history, preferences, logout, and every workspace page at phone width |
| Live MCP run with a local login provider | 16 checks passed, including 40 calls at the same time and a login provider that is down for a moment |
| Database migrations | A new database can go up, two steps down and up again. `alembic check` finds no difference |

### Found after opening the pull request

- **The pause between two requests could be too short.** The pause was counted from the moment a tab was opened, not from the moment the page was requested. On a busy computer, opening a tab is sometimes slow and sometimes fast, so a pause of 500 ms was once only 405 ms. The scanner now opens the tab first, then waits, then requests the page. A test opens one slow tab and measures the pause (107 ms instead of 300 ms with the old code).
- **The backend check on GitHub could not start.** GitHub changed `ubuntu-latest` to Ubuntu 26.04, and Playwright 1.58.0 cannot install Chromium there. This check now uses Ubuntu 24.04. The frontend check has a newer Playwright and did not need a change.

### What was not tested

- Real Google sign-in, Auth0, ChatGPT, Cloudinary and AI provider calls. They need real accounts, so they were replaced by local stand-ins or left out.
- The live servers on Vercel and Render.

### What you need to do on the real servers

| Setting | Where | Why |
| --- | --- | --- |
| `ENCRYPTION_KEY` | API | Without it, saved AI keys are protected by a public key (E4). |
| `AUTH_JWT_SECRET` | API | Must be set to a long random value (E10). |
| `OAUTH_PROXY_SECRET` | Website and API, same value | Needed for the login limit per visitor (E5) and Google login. |
| `SCAN_ALLOW_PRIVATE_TARGETS=false` | API and worker | Already the default on Render. Setting it makes the choice clear (E2). |

There is no new database migration.

# Second bug hunt (31 December 2026)

This file lists 25 bugs that the [first audit](2026-12-30-full-project-audit.md) did not find. **All 25 are fixed.** What was done stands under [Fix results](#fix-results). For each bug you can read what the user sees, why it happens, how it was proved, and how to fix it.

The first audit used the letters A to F. This one continues with G, H and I, so every bug has its own name.

## Words used in this file

| Word | Simple meaning |
| --- | --- |
| API | The Python server (`backend/`). It stores data and answers the website. |
| Crawl | A multi-page scan. The scanner follows links from one page to the next. |
| Redirect | A page that sends you on to another address. |
| WCAG | The international rules for accessible websites. Each rule has a number, such as 4.1.2. |
| axe-core | A well-known open-source tool that finds accessibility problems. |
| Status 500 | The server's way of saying "I crashed and have no explanation". |
| Database connection | A phone line to the database. The API has 15 lines, shared by all users. |
| Race | Two requests arrive at the same moment, and each one thinks that it is the first. |

## Overview

| Importance | Bugs | Count | Fixed |
| --- | --- | ---: | --- |
| High: wrong results, or a main feature that does not work | G1, G2, G3, G6, H1, H2, I1 | 7 | all 7 |
| Medium: a problem in some situations | G4, G5, H3, H4, H5, H6, H7, I2, I3, I4 | 10 | all 10 |
| Low: small or rare | H8, H9, H10, H11, H12, I5, I6, I7 | 8 | all 8 |

## How it was tested

1. The API code and the main website screens were read, looking for mistakes in logic, security, timing and error handling.
2. Each suspected bug was then tried on a **separate copy** of the project. It had its own PostgreSQL database, a small test website, a fake email service and a fake AI service. No real account, key or live server was used.
3. Website bugs were tried in a real Chromium browser.
4. Only bugs that really happened are listed. Where one part was not tried, the text says so.

## G. Scan results are wrong

### G1 (High, fixed): choosing WCAG 2.2 finds fewer problems than WCAG 2.1

- **What the user sees:** the newest standard looks stricter, but some problems disappear from the results.
- **Why:** WCAG 2.2 contains almost all rules of 2.1 and adds new ones. Our code asks axe-core for the 2.0 and 2.2 rules, and leaves out the 2.1 rules. It is like asking for books 1 and 3 of a series and forgetting book 2.
- **Proof:** the same page was scanned twice. With 2.1, three rules reported a problem: `autocomplete-valid`, `avoid-inline-spacing` and `image-alt`. With 2.2, only `image-alt` did.
- **Fix:** when the version is 2.2, also add the 2.1 tags. Place: `build_axe_tag_values` in `backend/app/services/axe_scanner.py`.

### G2 (High, fixed): "Compare scans" says that problems are resolved when nothing was fixed

- **What the user sees:** scan a website twice without changing it, then compare. The page shows "Resolved (2)" in green.
- **Why:** two features work against each other. By default, a repeated crawl skips pages that were scanned before. The comparison then does not find the old problems in the new scan, and concludes that they were fixed. In reality, those pages were not looked at.
- **Proof:** a website with three pages and three problems was scanned twice. The second scan checked one page and skipped two. The comparison showed 2 resolved, 0 new and 1 persistent.
- **Fix:** compare only pages that both scans really checked, and list the others under "Not checked this time". Place: `frontend/src/lib/scan-comparison.ts` and `ScanHistoryCompareView.tsx`.
- **Decision for you:** should skipping stay on by default? Somebody who repairs a website and scans again probably expects a full check.

### G3 (High, fixed): one page can be counted several times

- **What the user sees:** the same page and the same problems appear more than once, and other pages are never reached.
- **Why:** old links often redirect to a new address. The scanner remembers the address of the link, but does not check whether the page where it *arrives* was already scanned.
- **Proof:** three links led to `/target`, two of them through a redirect. The result was 5 pages, and 3 of them were `/target`. Its one problem was counted 3 times.
- **Fix:** after a page has loaded, compare its final address with the pages already scanned, and drop it when it is a repeat. Place: `_crawl_pages` in `backend/app/services/page_scanner.py`.

### G4 (Medium, fixed): "Stay within same domain" can be bypassed by a redirect

- **What the user sees:** pages of another website appear in the results.
- **Why:** the check looks at the link, not at the address where the link ends.
- **Proof:** with the setting on, a link that redirected from `127.0.0.1` to `localhost` was scanned. The scanner sees these as two different websites.
- **Fix:** check the final address too. This belongs in the same place as G3.

### G5 (Medium, fixed): pages that could not be scanned disappear silently

- **What the user sees:** fewer pages than expected, and no reason.
- **Why:** when a page is broken, or when the website's `robots.txt` file forbids it, the scanner moves on without writing that down.
- **Proof:** a start page had three links: one broken, one forbidden and one good. The scan said "complete" with 2 pages, 0 skipped and no message.
- **Fix:** save these addresses with a short reason, such as "not found" or "blocked by robots.txt", and show them in the report. This needs a new database field.

### G6 (High, fixed): reports show the wrong WCAG rule

- **What the user sees:** for every problem, the rule is shown as "WCAG 2.0 A" and not as its real number, such as "WCAG 4.1.2". The "WCAG Principles" box also counts problems in the wrong group.
- **Why:** the scanner saves a list such as `["WCAG 2.0 A", "WCAG 4.1.2"]`. The first item is the *version* and the second is the *rule*. The website takes the first number that it finds, so it reads the version. The `2` in "2.0" then puts the problem in group 2, "Operable".
- **Proof:** three problems belonged to rules 1.1.1, 4.1.2 and 3.1.1. The report showed Perceivable 1, **Operable 2**, Understandable 0, Robust 0. It should be 1, 0, 1, 1. The Issues page and the CSV file also showed "WCAG 2.0 A".
- **Why the tests missed it:** the test uses `"WCAG 1.1.1 A"`, a form that the scanner never creates.
- **Fix:** only accept numbers with three parts, such as 4.1.2. Use the scanner's real form in the tests. Place: `getIssueWcagReference` in `frontend/src/lib/saved-scans/issues.ts` and `buildWcagPrinciples` in `reports.ts`.

## H. Website problems

### H1 (High, fixed): typing `example.com` shows `[object Object]`

- **What the user sees:** many people leave out `https://`. The scan then fails with the text `[object Object]`.
- **Why:** the API answers with a *list* of mistakes, but the website expects a sentence. When JavaScript turns such a list into text, the result is `[object Object]`.
- **Proof:** done in the browser, with a screenshot.
- **Fix:** add `https://` when it is missing, and turn every API error into a readable sentence in one shared function. Place: `useDashboardScan.ts` and the error helpers in `frontend/src/lib/`.

### H2 (High, fixed): Print and PDF contain the problems of only one page

- **What the user sees:** the PDF of a multi-page report looks complete, but the details of the other pages are missing.
- **Why:** on the screen you click a page to see its problems. Printing uses the same view, so it prints only the page that is selected.
- **Proof:** a report with 3 problems on 3 pages had only 1 problem card in print view.
- **Fix:** add a print-only part that lists all pages. Place: `frontend/src/components/reports/PagesTab.tsx`.

### H3 (Medium, fixed): sorting the scan history sorts only the 10 scans on the screen

- **What the user sees:** "Most issues" does not show the scan with the most issues, and "Oldest first" does not show the oldest scan.
- **Why:** the API always sends the 10 newest scans. The website sorts those 10 afterwards.
- **Proof:** of 15 scans, the oldest one had 90 issues. It was not on page 1 for either choice.
- **Fix:** send the chosen order to the API and let the database sort. Place: `list_saved_scans` in `scan_history_repository.py`, `api/scans.py` and the scan history page.

### H4 (Medium, fixed): one short network problem stops the progress display

- **What the user sees:** "Failed to fetch" and "Could not check scan status", although the scan is still running well.
- **Why:** the website asks "are you finished?" again and again. After one failed question it gives up.
- **Proof:** one single status request was blocked. The page stopped, while the scan was still running on the server.
- **Fix:** try again a few times, with a growing pause, before giving up. Place: `pollScanUntilComplete` in `frontend/src/lib/scan-polling.ts`.

### H5 (Medium, fixed): a running scan is lost from view when you change page

- **What the user sees:** start a scan, open another page and come back. The dashboard says "Ready to scan". The history page says "Running" until you reload it, even when the scan is finished.
- **Why:** the dashboard remembers its scan only while it is open. The history page loads its list once.
- **Proof:** done in the browser. Six seconds after the scan ended, the history page still said "Running". After a reload it was correct.
- **Fix:** when the dashboard opens, ask the API for a scan that is still running and follow it. On the history page, refresh the list while a scan is running.

### H6 (Medium, fixed): a setting changed while saving is lost

- **What the user sees:** click Save, then quickly change another setting. When "Preferences saved" appears, the second change jumps back.
- **Why:** when the save ends, the page replaces everything on the screen with the server's answer. That answer does not know about the second change.
- **Proof:** saving was slowed down to 2.5 seconds. The second switch went from off to on, and back to off after the save.
- **Fix:** keep changes that were made after the click, or lock the form while it saves. Place: `handleSave` in the preferences page.

### H7 (Medium, fixed): when your login ends, you stay on a broken page

- **What the user sees:** "Invalid or expired session." with empty data and no button to log in. This also happens on your other devices after a password reset, because a reset ends all old logins.
- **Why:** the website has its own login ticket and does not notice that the API ended the session.
- **Proof:** the session was ended in the test database. The history page stayed open with only the error text.
- **Fix:** when the API answers "not logged in" (status 401), log out on the website and open the login page with a short explanation.

### Small website bugs

| # | What the user sees | Why | Fix |
| --- | --- | --- | --- |
| H8 (Low, fixed) | The search box in the scan history shows `Search by URL or domain\u2026`. | `\u2026` is a code for "…", but it is not translated in this kind of text. | Type the real character "…". |
| H9 (Low, fixed) | When the server is restarting, the message is `Unexpected token '<' … is not valid JSON`. | The hosting service answers with a web page, and the code tries to read it as data. | Use the shared error function from H1. |
| H10 (Low, fixed) | After clicking "Clear" for the AI key, the label still says "Configured" until you save. | The label looks only at the saved value. | Also look at `clear_api_key`. |
| H11 (Low, fixed) | Turning off "Animate scan progress" does not stop the animation of the bar. | The setting is only given to the notifications, not to the bar. The bar still moved for 0.4 seconds per step. | Give the setting to `ProgressPanel` too. |
| H12 (Low, fixed) | Letters such as é may look wrong when the CSV file is opened in Excel. | The file does not start with the mark that tells Excel which alphabet is used. The missing mark was checked, but the file was not opened in Excel. | Write that mark (`\uFEFF`) at the start. |

## I. API problems

### I1 (High, fixed): slow AI answers can make the whole app wait

- **What the user sees:** every page becomes very slow for everybody.
- **Why:** each request keeps its database connection while it waits for the AI service, up to 45 seconds. There are 15 connections. It is like 15 people keeping all phone lines busy while they are on hold. This request also has no limit per user, so one person can cause it.
- **Proof:** 16 AI requests were sent together, and each took 12 seconds. Another user, who only opened the scan list, waited 11.6 seconds. Normally that took 0.6 seconds in this test.
- **Fix:** give the connection back before calling the AI service and take a new one to save the answer. Also add a limit per user. Place: `backend/app/api/repairs.py`.

### I2 (Medium, fixed): after a restart, a scan can stay "Running" for ever

- **What the user sees:** a scan that never ends and that Cancel cannot stop.
- **Why:** in `background` mode the scan runs inside the API program. When that program stops, nobody is left to finish the scan. The clean-up only knows scans from the separate worker.
- **When it happens:** only in `background` mode, which is the default when `SCAN_EXECUTION_MODE` is not set. The documentation says that production uses `worker`, where the clean-up works.
- **Proof:** the API was stopped during a scan and started again. The scan stayed "running". Cancel was accepted but changed nothing, even when the scan looked 3 days old.
- **Fix:** when the API starts in `background` mode, mark unfinished scans as failed with the message "The server restarted. Please scan again."

### I3 (Medium, fixed): unusual answers from the AI service crash the request

- **What the user sees:** a general error, when "the AI service is busy" or "the key is not valid" would help.
- **Why:** the code expects one exact form of answer.
- **Proof:** eight unusual answers were tried. Seven gave status 500, for example a web page in place of data, an error written as plain text, and a "confidence" text longer than the 32 characters that fit in the database.
- **Fix:** check the form of each answer and always end with a clear message (status 502). Change an unknown confidence to "medium". Place: `backend/app/services/repair_suggestion_service.py`.

### I4 (Medium, fixed): clicking "Sign up" twice can show a server error

- **What the user sees:** an error, although the account was created.
- **Why:** this is a race. Every request first checks whether the email address exists, and they all see "no". The database then accepts only the first.
- **Proof:** 5 sign-ups were sent at the same time, for 4 addresses. Of 20 requests, 4 worked and 16 gave status 500. No double account was created.
- **Fix:** catch this database answer and return the normal message "An account with this email already exists". Check the Google login code as well, because it is built in the same way (read, not tested). Place: `backend/app/repositories/auth_repository.py`.

### Small API bugs

| # | What happens | Proof | Fix |
| --- | --- | --- | --- |
| I5 (Low, fixed) | The very first visit of a new user can fail when two requests ask for the preferences at once. | 8 of 64 simultaneous first requests gave status 500. | When the row exists already, read it again. |
| I6 (Low, fixed) | Searching for `%` or `_` finds everything, because the database reads them as "any text" and "any letter". | Searching `a_a` found 3 scans with "aga" in the address. | Mark these characters as normal text. |
| I7 (Low, fixed) | Some input is not checked. | The address `http://[abc` in the scan queue, and a search with an invisible zero character, gave status 500. An address of 300,000 characters and a scan mode called "banana" were saved. | Check the form and length, and answer with a clear message (status 422). |

## Suspected, but not a bug

- **Clicking "Generate" several times at once:** no crash. Four requests at the same moment all worked. They did make four AI calls, which can cost money. The button itself prevents a double click, and the limit from I1 also helps.
- **An invisible zero character inside a scanned page:** the scan finished normally.
- **An AI answer that is cut off halfway:** already gives a clear message.

## Fix results

Each fix started with a test that failed because of the bug. Afterwards the tries from this report were repeated, with the same small test website, a real PostgreSQL database and a real Chromium browser.

| Bug | Before | After |
| --- | --- | --- |
| G1: WCAG 2.2 | 1 of 3 rules reported a problem | The same 3 rules as with 2.1 |
| G2: comparison | "Resolved (2)", although nothing was fixed | "Resolved (0)", and the 2 other pages stand under "Not checked this time" |
| G3: repeated page | 5 pages, 3 of them the same | 3 different pages, and the problem is counted once |
| G6: rule number | "WCAG 2.0 A"; groups 1, 2, 0, 0 | "WCAG 1.1.1", "WCAG 4.1.2", "WCAG 3.1.1"; groups 1, 0, 1, 1 |
| G4: redirect to another website | A page of the other website was scanned | It is not scanned, and stands in the report with the reason "The link leads to another website" |
| G5: pages that could not be scanned | 2 pages, no message | "2 scanned · 0 skipped · 2 could not be scanned", each with its reason: "Page not found (404)" and "Blocked by the website's robots.txt file" |
| H1: `example.com` | `[object Object]` | The scan starts with `https://example.com`. A wrong address gives "Enter a valid website address, for example https://example.com." |
| H2: print and PDF | The problems of 1 page | The problems of all pages, whichever tab is open |
| H3: order of the history | Of 15 scans, the one with 90 issues was not on page 1 | It is the first one for "Most issues" and for "Oldest first" |
| H4: short network problem | One failed request stopped the display | 3 requests failed in 4.5 seconds. No error was shown, and the page followed the scan to its end |
| H5: leave and come back | "Ready to scan", and "Running" in the history until a reload | The dashboard follows the scan again, and the history updates itself |
| H6: change while saving | The second change jumped back | It stays, and "You have unsaved changes" is shown |
| H7: ended login | Only an error text | The login page says "Your login has ended. Log in again to continue." After the login you are back on the same page |
| H8: search box | `Search by URL or domain\u2026` | "Search by URL or domain…" |
| H9: server answers with a web page | "Unexpected token '<'" | "The server is not available right now. It may be starting up. Try again in a minute." |
| H10: "Clear" for the AI key | "Configured" until you save | "Not configured" at once. Discard brings "Configured" back, and Save removes the key |
| H11: animation of the bar | 0.4 seconds per step, also when turned off | No animation when turned off, and 0.4 seconds when turned on |
| H12: CSV file | No mark at the start | The file starts with the mark, and `é` is read correctly as UTF-8. It was not opened in Excel |
| I1: slow AI | Another user waited 11.1 seconds | 0.3 seconds. Each user can start 10 AI requests per minute (`RATE_LIMIT_REPAIR_PER_MINUTE`) |
| I2: restart during a scan | "Running" for ever | "The server restarted. Please scan again." A scan that you had asked to cancel becomes "Cancelled" |
| I3: unusual AI answers | 7 of 8 gave status 500 | 10 answers were tried, none gave status 500. An answer that we can use is saved. The others give status 502 with a clear message |
| I4: double sign-up | 16 of 20 gave status 500 | 4 accounts were made, and the other 16 requests got "An account with this email already exists". Five Google logins at once gave one account |
| I5: first visit | 8 of 64 first requests gave status 500 | All 64 worked, and each user has one row of preferences |
| I6: search | `a_a` also found "aga" | `a_a` finds only "a_a", and `%` finds only addresses with a `%` |
| I7: input that is not checked | Status 500, or nonsense was saved | 9 kinds of wrong input were tried. Each gave status 422 with a clear message |

### Good to know

- **Old scans keep their old results.** The fixes work for new scans. A site that you scanned with WCAG 2.2 before can now show "New Issues" although nobody changed it, because the scanner now looks for more problems.
- **A page that is dropped is still loaded first.** This is true for a repeated page and for a page on another website, because the scanner only knows the final address after loading. To protect the scanned website, a scan stops after a number of dropped pages (twice the page limit, and at least 10).
- **Old scans do not know which pages could not be scanned.** The new database column `unscanned_pages` (migration f078) is empty for them.
- **The connection may be gone for about half a minute.** After that, the dashboard still says "Could not check scan status", and the scan goes on at the server.
- **A single-page scan in `background` mode cannot be found again** after you leave the page, because it is saved only when it is finished. It appears in the history then. In `worker` mode it can be followed.
- **Use one API program per database in `background` mode.** When one of them starts, it ends all unfinished background scans, also those of the other one. Scans of a worker are never touched.
- **Problems without a rule number**, such as general good advice, are still counted under "Robust". That was so before, and is a choice to make later.
- **A waiting AI request still uses one of the server's 40 workers.** Workers handle requests, and they are not the same as database connections. With very many users at once this could become the next limit.
- **A single-page scan also keeps its database connection while it runs**, but only in `background` mode. The live server should use `worker` mode, where this does not happen. Place: `backend/app/api/scans.py`.
- **Accounts that saved the scan mode "Sitemap" now see "Single page".** Older versions let people choose it, but the scanner always treated it as a single page. Nothing changes for their scans.
- **The limits for text are wide.** An address can have 2048 characters and an API key 512. Settings that were saved before and are longer can still be read, but must be shortened before the next save.
- **Every message on the preferences page has a check mark,** also an error message. That was so before. It is a small thing to improve later.

## Suggested order for fixing

Everything is done. This was the order:

1. **Correct results first:** G1, G6, G3 with G4, and G2. A tool that measures accessibility must be right.
2. **What every user meets:** H1 with H9, H2 and H3.
3. **Stability:** I1, I3, I4 and I2.
4. **Comfort:** H4, H5, H6, H7 and G5.
5. **Small ones together:** H8, H10, H11, H12, I5, I6 and I7.

Each fix started with a test that failed because of the bug. The same test now passes, and protects against the bug coming back.

## What was not checked

- The live website, and the real AI, email, Google and ChatGPT connections.
- The connection for AI apps (MCP) was read again but not tested again. The first audit tested it.
- The public pages, such as the home and about pages, were not read again.
- Other browsers than Chromium, and phones.

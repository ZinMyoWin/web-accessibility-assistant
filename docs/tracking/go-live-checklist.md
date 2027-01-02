# Go-live checklist

**Status: NOT DONE** (written on 31 December 2026)

This is the work that is left before the new version is live. The code is finished and tested, but the live servers do not have its settings yet. It is like a shop that is ready to open, but the electricity is not connected.

Do the steps in this order. Tick a box (`[x]`) when it is done.

> **Never write a secret value in this file, in Git or in a chat with an AI tool.** Type it directly into Render or Vercel. This file only has the names.

## 1. Settings on Render

Open the service in Render, then **Environment**. If a secret already has a value, **keep it**: a new `ENCRYPTION_KEY` makes saved AI keys unreadable, and a new `AUTH_JWT_SECRET` logs everybody out.

**API service, for emails.** Without these, new users cannot sign up. The [account email guide](../guides/account-emails.md) explains each step.

- [ ] Brevo account made, sender address confirmed, and API key created
- [ ] The addresses of the Render server are allowed in Brevo
- [ ] `EMAIL_DELIVERY=brevo`
- [ ] `BREVO_API_KEY`
- [ ] `EMAIL_FROM_ADDRESS`
- [ ] `FRONTEND_BASE_URL` (the address of the live website)

**API service, for security**

- [ ] `ENCRYPTION_KEY` (protects saved AI keys)
- [ ] `AUTH_JWT_SECRET` (protects logins)
- [ ] `OAUTH_PROXY_SECRET` (needed for Google sign-in and for the limit per visitor)

**API service and scan worker, for scans**

- [ ] `SCAN_ALLOW_PRIVATE_TARGETS=false` on the API service
- [ ] `SCAN_ALLOW_PRIVATE_TARGETS=false` on the scan worker

## 2. Settings on Vercel

- [ ] `OAUTH_PROXY_SECRET` has the same value as on Render

## 3. Move the new version to `master`

This step updates the live website, so steps 1 and 2 come first.

- [ ] Check which branch Render uses (`master` or `fullstack-dev`)
- [ ] All checks on [pull request 7](https://github.com/ZinMyoWin/web-accessibility-assistant/pull/7) pass
- [ ] Pull request 7 is merged into `master`
- [ ] Render and Vercel both run the new version

## 4. Test the live website with a real account

- [ ] Sign up, open the email and confirm the address
- [ ] Reset a password
- [ ] Sign in with Google
- [ ] Scan a page
- [ ] Ask ChatGPT for the latest scan

## When everything is done

1. Change the status at the top to **DONE**.
2. Delete the "Reminder: go live" part from `AGENTS.md` and `CLAUDE.md`, so nobody is reminded anymore.

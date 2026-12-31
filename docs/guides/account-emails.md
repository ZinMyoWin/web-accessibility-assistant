# Account emails: what they do and how to turn them on

AccessAudit sends two kinds of email:

1. **"Confirm your email"** after sign-up.
2. **"Reset your password"** after "Forgot password?".

This guide explains why they exist, how they work, and how to set them up.

## Why do we confirm an email address?

Anybody can type any address into a sign-up form. Imagine this story:

1. Bob signs up with **Anna's** address and his own password.
2. Later, Anna clicks "Continue with Google". Her address already has an account, so she lands in it.
3. Bob still knows the password. He can log in and read Anna's scans.

It is like a mailbox with somebody else's name on it. Before we trust the name, we send a letter to that mailbox and see who answers.

## What happens, step by step

### A new account

1. You sign up. The API saves the account, but `email_verified_at` in the `users` table is empty. Empty means "not confirmed".
2. The API makes a **token**: a long random text that nobody can guess. It emails you a link with this token. The database only keeps a **hash**, which is a one-way fingerprint. Somebody who reads the database cannot rebuild the link from it.
3. You open the link and enter your password.
4. The API checks both. The link shows that you can read the inbox. The password shows that you made the account. Then it fills in `email_verified_at` and logs you in.

**Why is the click alone not enough?** In the story above, Anna would get Bob's confirmation email. If one click were enough, Anna could confirm Bob's account by accident. Anna does not know Bob's password, so her click changes nothing.

| After sign-up | Behind the link in the email |
| --- | --- |
| ![The page after sign-up says "Check your email"](images/account-emails-check-your-email.png) | ![The confirmation page asks for the password](images/account-emails-confirm.png) |

### An old account that was never confirmed

Nothing is deleted. At the next password login, the API emails a link and the page says "Confirm your email first". After that, login works as before. If you are already logged in, you stay logged in until that login ends (7 days at most).

An account with an invented address, such as `test@test.com`, can no longer log in, because nobody can open its email. Sign up again with a real address.

### "Continue with Google"

Google has already checked the address, so no email is needed.

| What exists for this address? | What happens |
| --- | --- |
| Nothing | A new, confirmed account is made. |
| A confirmed account | You use the same account with both ways to log in. |
| An unconfirmed account | You **take it over safely**. The scans stay. The old password, open logins, unused links, ChatGPT link, saved AI key and notification address are removed. |

In the story, Bob is locked out completely. If the unconfirmed account was really yours, you may have to link ChatGPT and enter your AI key again. You can set a new password with "Forgot password?".

### "Forgot password?"

The link works once, for 1 hour. The page gives the same answer for every address, so nobody can use it to find out who has an account.

If the email settings are missing, the page says "We cannot send emails right now". It says this for every address too, because the API looks at its settings before it looks for the account.

**What if Brevo refuses one email?** The page still says "sent", because the API sends the email after it has answered. The reason is in the API log. A failed email costs you nothing:

1. Anna asks for a link at 10:00. It arrives.
2. She asks again at 10:05, but Brevo has a problem and the email fails. The API deletes this second link, so it does not count towards the limit below.
3. The link from 10:00 still works.
4. At 10:10 she asks once more, and this email is sent. Only now does the link from 10:00 stop working. The newest link is the one to use.

When she sets a new password, all her other reset links stop working.

For an unconfirmed account, a reset does the same safe takeover as Google, because the person who opened the link owns the inbox.

### Limits

**Emails:** one address gets at most 5 emails of each kind per hour. This stops somebody from filling a stranger's inbox. Emails that failed do not count. When the limit is reached, no new email is sent, and the newest link you have keeps working.

**Attempts:** a visitor can try to sign up, log in, confirm or reset at most 10 times a minute, all together. To count per visitor, the API must know who is asking. These forms therefore take this way:

1. Your browser sends the form to our own website, for example to `/api/account/signup`.
2. Vercel, which runs the website, knows your internet address. The website server adds it, together with the secret `OAUTH_PROXY_SECRET`, and passes the form on to the API.
3. The API checks the secret and counts the attempt for your address. Without the right secret it ignores the address, because anybody could invent one.

It is like a receptionist who writes your name on a form before passing it on. The office only trusts forms with the receptionist's stamp. The stamp (the secret) stays at the desk: your browser never gets it.

**This needs the same `OAUTH_PROXY_SECRET` on Vercel and on the API.** Without it, and outside Vercel (for example with Docker), all visitors share one limit of 10 a minute.

## On your own computer

Set this for the API:

```text
EMAIL_DELIVERY=log
```

Nothing leaves your computer. The API prints the email in its window, like this:

```text
[email] Not sent, only printed.
To: anna@example.com
Subject: Confirm your email for AccessAudit

http://localhost:3000/verify-email?token=...
```

Copy the link into your browser. Both Docker Compose files already use this mode. With Docker, read the email with:

```powershell
docker compose logs backend --tail 30
```

If your website runs on another port, set `FRONTEND_BASE_URL`, for example `FRONTEND_BASE_URL=http://localhost:3001`.

## On the real servers, with Brevo

We use the Brevo **web API**, not SMTP (the classic way to send email). [Render's free servers block SMTP](https://render.com/changelog/free-web-services-will-no-longer-allow-outbound-traffic-to-smtp-ports), but they allow normal web requests.

**Do these steps before you deploy this version.** The new version refuses sign-ups, and logins of unconfirmed accounts, while it cannot send email.

1. Make a free account at [brevo.com](https://www.brevo.com). The free plan sends about 300 emails a day.
2. In Brevo, open **Senders, domains, IPs → Senders** and add the address that your emails should come from. Brevo sends a 6-digit code to it. Enter the code.
3. Open **SMTP & API → API keys** and create a key. Treat it like a password: never put it in the code, in Git or in a chat.
4. In Render, open the **API** service → **Environment**, and add:

   | Name | Value |
   | --- | --- |
   | `EMAIL_DELIVERY` | `brevo` |
   | `BREVO_API_KEY` | the key from step 3 |
   | `EMAIL_FROM_ADDRESS` | the address from step 2 |
   | `EMAIL_FROM_NAME` | optional, `AccessAudit` if empty |
   | `FRONTEND_BASE_URL` | the address of the website, for example `https://web-accessibility-assistant.vercel.app` |

   The scan worker and Vercel need none of these.
5. **Allow your server in Brevo.** Brevo can refuse requests from servers it does not know, sometimes weeks later, even with a correct key. In Render, open the API service → **Connect → Outbound** to see its addresses. Add them in Brevo under **Security → Authorized IPs**. See [Brevo's explanation](https://help.brevo.com/hc/en-us/articles/5740111683858).
6. Deploy. `start.sh` runs the database migration `9848b576f077` by itself.
7. Test it with your own address: sign up, open the email, log in. Then test "Forgot password?".

**If the sender is a Gmail address,** Brevo [shows one of its own addresses](https://help.brevo.com/hc/en-us/articles/14925263522578) as the sender, and more emails may land in spam. With your own domain (a name such as `myproject.com`) this goes away. You then only change the sender in Brevo and `EMAIL_FROM_ADDRESS`.

## When something does not work

Look at the log of the API first. It never shows links (except in `log` mode) or keys.

| What you see | Why | What to do |
| --- | --- | --- |
| Warning at start: "Sign-up, email confirmation and password reset do not work" | A setting is missing. The first sentence says which one. | Add the setting and restart. |
| "We cannot send emails right now" at sign-up or "Forgot password?" | The same. At sign-up it can also mean that Brevo refused the email. | Read the line "Brevo refused an email" in the log. |
| `Brevo refused an email (401)` with "unrecognised IP" | Brevo does not know your server. | Step 5 above. |
| `Brevo refused an email (401)` with "Key not found" | The key is wrong or was deleted. | Make a new key. |
| No error, but no email | It is in spam, the limit of 5 per hour is reached, or Brevo refused a reset email. | Look in spam and in the API log. In Brevo, open **Transactional → Logs**. |
| "Too many authentication attempts" although you tried once | All visitors share one limit. | Set the same `OAUTH_PROXY_SECRET` on Vercel and on the API. |
| The link opens `localhost` | `FRONTEND_BASE_URL` has the wrong value. | Set it to the real website address. |

## Where is the code?

| File | Job |
| --- | --- |
| [email_service.py](../../backend/app/services/email_service.py) | Reads the settings, writes the text and sends or prints the email. |
| [api/auth.py](../../backend/app/api/auth.py) | The rules: when to send, when to refuse, when to log in. |
| [auth_repository.py](../../backend/app/repositories/auth_repository.py) | Saves and finds links. `claim_unconfirmed_account` is the safe takeover. |
| [api/account/\[action\]/route.ts](<../../frontend/src/app/api/account/[action]/route.ts>) | Runs on the website server. Passes the sign-up and password forms on to the API. |
| [api-server.ts](../../frontend/src/lib/api-server.ts) | `visitorHeaders` adds the visitor's address and the secret. |
| [migration f077](../../backend/alembic/versions/9848b576f077_add_email_verification.py) | Adds `users.email_verified_at` and the table `email_verification_tokens`. |
| [verify-email/page.tsx](<../../frontend/src/app/(auth)/verify-email/page.tsx>) | The page behind the confirmation link. |
| [test_account_emails.py](../../backend/tests/test_account_emails.py) | One test for each rule on this page. |

**Example, from click to login:** `verify-email/page.tsx` calls `confirmEmail` in [AuthContext](../../frontend/src/lib/contexts/AuthContext.tsx). That asks NextAuth, the login library of the website, to log in. [auth-options.ts](../../frontend/src/lib/auth-options.ts) sends the token and the password to `POST /auth/verify-email`. The API confirms the address and returns a login ticket, and NextAuth keeps it in a cookie.

## Going back

`alembic downgrade 9848b576f076` removes the column and the table. Accounts and scans stay. The information about who confirmed is lost, so after a new upgrade everybody confirms again.

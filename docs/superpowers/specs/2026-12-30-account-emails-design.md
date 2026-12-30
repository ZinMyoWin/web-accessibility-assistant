# Account emails: design (30 December 2026)

This note says what we build and why. The guide for setting it up is [docs/guides/account-emails.md](../../guides/account-emails.md).

## The problem

1. "Forgot password" creates a reset link, but nobody receives it.
2. Sign-up never checks that you own the email address. Somebody can register with *your* address first. If you later use "Continue with Google", you land in their account, and they still know its password.

## Decisions made by the project owner

| Question | Decision |
| --- | --- |
| Which email service? | **Brevo**, through its web API. Render's free servers block the normal email ports, and Brevo does not need your own domain. |
| What about old accounts that never confirmed? | They must confirm **at their next password login**. Nothing is deleted. |
| Google sign-in finds an unconfirmed account? | The Google user **takes over safely**. The scans stay. The old password, open logins, ChatGPT link and saved AI key are removed. |

## How it works

`users.email_verified_at` is a date. Empty means "not confirmed yet".

| Action | Result |
| --- | --- |
| Sign up | The account is saved as unconfirmed and a link is emailed. No login yet. |
| Open the link | The page asks for the password. Correct password + valid link = confirmed and logged in. |
| Log in while unconfirmed | After the *right* password: a new link is emailed and the page says "confirm first". |
| Forgot password | The reset link is emailed. Using it also confirms the address, because only the owner can read that inbox. |
| Google sign-in | Google has already checked the address. A new account is confirmed at once. An unconfirmed one is taken over safely. |

### Why does the confirmation page ask for the password?

Imagine Bob registers with Anna's address. Anna receives the email and clicks the link out of curiosity. If a click were enough, Bob's account would now be confirmed, and Bob could log in as Anna. Anna does not know Bob's password, so with this rule her click changes nothing. She can use "Forgot password" to make the account hers.

### Why does a password reset also clean an unconfirmed account?

It is the same situation as with Google: the person who can read the inbox arrives, and an older login may belong to somebody else. So both use the same cleaning function.

## Sending

`EMAIL_DELIVERY` has three values:

- `off` (default): nothing is sent or printed. Sign-up and "Forgot password" answer "not available". A missing setting must never quietly switch the check off.
- `log`: for your own computer. The email is printed in the API window. Nothing leaves the computer.
- `brevo`: real emails. Needs `BREVO_API_KEY`, `EMAIL_FROM_ADDRESS` and `FRONTEND_BASE_URL`.

One address gets at most 5 emails of each kind per hour, so nobody can flood a stranger's inbox. "Forgot password" sends after the answer has gone out, so the answer time does not show whether an account exists. Emails that failed do not count, and they do not end an older link that works.

## Not included

- Changing the email address of an account.
- Scan notification emails. The Preferences page already marks what does not work yet.

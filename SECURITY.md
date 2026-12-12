# Security policy

Sanadi AI is a hackathon prototype. It holds **fictional demo data only** and is
not yet approved for real patients.

## Reporting a problem

Please report security problems **privately**, not in a public issue:

1. Open this repository on GitHub.
2. Go to **Security → Report a vulnerability**.
3. Describe what you found, how to reproduce it, and what an attacker could do.

We aim to reply within **5 working days** and to tell you when it is fixed.
Please give us reasonable time to fix a problem before you talk about it publicly.

## Please do

- Test only with the demo accounts or accounts you created yourself.
- Stop and tell us if you reach data that is not yours.
- Keep requests low (the API is rate limited).

## Please do not

- Access, change or delete other people's data.
- Run denial-of-service tests, spam, or social engineering against people.
- Test the AI providers (Anthropic, Google, Rouast Labs) themselves. Report
  their problems to them.

## In scope

- The web app (`frontend/`) and API (`backend/`) in this repository.
- The deployed demo sites built from it.

## What is already in place

Sign-in with lockout and two-step codes, short-lived tokens with rotating
refresh cookies, deny-by-default access checks, encrypted health fields,
placeholders instead of names when calling AI providers, an append-only audit
log, rate limits, security headers, and automated security tests and
dependency scans on every push.

## Supported versions

Only the latest `main` branch is supported.

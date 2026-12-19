# Project status

## Working and tested
- Upload, validation, deduplication, encrypted storage (AES-256-GCM, per-tenant keys, key rotation), malware scanning
  hook (clamd protocol).
- Classification pipeline: rules (L0), trained model (L1, evaluated on a holdout then refitted), optional LLM (L2) with
  evidence checks, confidence routing, human review with approve/correct decisions and history.
- Background jobs: atomic claims, recovery sweep, idempotent results.
- Accounts: sign-in with httpOnly cookies and CSRF checks, logout that revokes sessions, password reset by e-mail,
  user management, shared login throttling (Redis).
- Security: row-level security on documents (PostgreSQL), PII masking in responses, encrypted extracted text, audit log.
- Taxonomy versioning, suggested splits for multi-document PDFs (applied on request), metrics endpoint, backups.
- Frontend: all screens above; accessibility checked with axe-core (0 violations on 11 screens); keyboard path checked.

## Test evidence
- Backend: 104 pass on SQLite (4 PostgreSQL-only skipped); 108 pass on PostgreSQL 16.
- Frontend: 23 unit tests pass; production build passes.
- Browser (headless Chromium, PostgreSQL, RLS enforced): sign-in, upload, review, forged-change refusal, sign-out: 6/6.
- Accessibility (axe-core): 0 violations on 11 screens. Keyboard path: passes.

## Not done, and why
- Accuracy on real documents is unmeasured. It needs labelled documents from your collection. The evaluation script
  exists (scripts/evaluate.py); no accuracy claim is made.
- ClamAV signatures are not verified. The signature database hosts (database.clamav.net, packages.clamav.net,
  current.cvd.clamav.net, ftp.clamav.net) were unreachable from the build environment; the scanner protocol is tested
  against a fake daemon.
- GitHub Actions CI: skipped at the owner's request. The workflow file is included but has not been run.
- Full commercial visual redesign was not done. Done: consistent styling, a guided empty state on the dashboard, and a
  review screen checked by eye in browser screenshots. Screenshots are in e2e/screens.
- Load testing covers one API process on one CPU (docs/loadtest.md). Scale-out is untested.

## Production readiness
Not production-ready. Before real documents: run the labelled evaluation, verify ClamAV signatures, run CI, complete an
independent security review, and rehearse a restore.

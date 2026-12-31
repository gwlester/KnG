# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
See `Version.MD` for the current base version and `ReleseNotes/` for
per-tag release notes once releases begin.

## [Unreleased]

### Changed

- Search descriptions of six pages (Contact, Just for Fun, FindCache, Training, two blog posts) reworded to 25-160 characters, the length search engines show.
- The app icons on the Virtual Church Musician and Just for Fun pages have a text for those who cannot see them (reported by Bing Webmaster Tools).
- Just for Fun page: Starfall is now called Sun Barons, at `sunbarons.kng-consulting.com` (name, links, map picture; "How to play" goes to the public guide).
- Just for Fun page: a card for Starfall, the space strategy game (blurb, map picture, links to play and to its help). The page's introduction no longer says that everything on it works without an account.
- VCM Runner for Android: Offsite mode (save a service on the phone, run it with no network) on the home page, the VCM page (new feature card), the FAQ, and a new training video, "Running a service away from church".
- Download page: the Windows installer defaults to the MSI for every desktop app (VCM Administrator, Services, Templates and Runner joined the Server and MIDI Player); the EXE is still offered as the other choice.
- FastSpring: the download page's Buy a license button now opens the live storefront (`kngconsulting.onfastspring.com`) instead of the test one, so real card payments are accepted.
- Order Information box (after a purchase or Test Drive request): links to the offline license page, which was not linked from anywhere.
- Download page: the VCM Server and VCM MIDI Player have a "Buy a license" button that opens the FastSpring checkout. Downloads stay open to everyone; the license a purchase issues is what unlocks the paid apps.

- Downloads infrastructure: removed the retired access-code rate-limit DynamoDB table, the download Lambda's unused settings (`PASSWORD_REQUIRED_APPS`, `RATE_LIMIT_*`, `LICENSE_ISSUANCE_TABLE`) and its DynamoDB permissions.

- Download picker: the "Current release" and "Previous release" labels now show the selected app's own releases (the status call takes an optional `app`), so they match what the Download button serves (#6).

- Downloads no longer need an access code: VCM Server and MIDI Player download like every other app, on every channel, and the license files are what protect them (decided 2026-11-04). The download Lambda drops the purchase / Test Drive code check and its per-IP rate limit; a POST from an older cached page is answered with the address as JSON and its body ignored. The update-check reply keeps `requires_access_code` (now always false) so existing clients still parse it. The page loses the Access code field; the order and Test Drive result boxes still show the reference and activation key, which are for activating the license in the Admin app. No FormatVersion change. The now-unused `PASSWORD_REQUIRED_APPS`, `RATE_LIMIT_*` and `LICENSE_ISSUANCE_TABLE` settings in `terraform/downloads.tf` can be removed in a later cleanup.
- Downloads page: new "Release channel" selector (Stable releases only, default; Stable and beta; Stable, beta and alpha) so testers can reach alphas and betas once a stable release exists. The download Lambda's status, download and document calls accept `channel=stable|beta|any` (additive, FormatVersion 1 unchanged; no channel means stable, as before) and resolve `current`/`previous` per app on that channel. An unknown channel is a 400.
- FindCache log upload accepts API version 3: the body is JSON `{"description", "log"}` and the description (1..1000 characters) is required. Each upload also writes a `<id>.json` record (id, time, version, device, description, log key) beside the `.txt`. Version 2 is still accepted with an empty description until the app update is out. New daily digest Lambda `kng-findcache-digest` emails one summary (reason, version, device, `aws s3 cp` command) to the contact inbox. A log with no `.json` record (uploaded before records existed) is listed too, from its time and size. Needs a local `terraform apply` first (new EventBridge permissions for the deploy role).
- FindCache log upload is now API version 2: the log must end with the app's own "Uploading debug log: FindCache <version>, Android <os> (API n), <device>" entry, matching `X-App-Version`, or it is rejected (400). Version 1 is told to update the app. The upload function is capped at 5 concurrent runs (needs a `terraform apply`).
- Downloads: `publish_release.py` also accepts Android-only tags (`runner-android-v1.0.5`, `services-android-…`, `templates-android-…`): each publishes only that app's Android file and its own retention group, so the desktop app's release is untouched.
- Downloads: VCM apps are released independently. `publish_release.py` accepts per-app tags (`runner-v1.0.2-a.2`: publishes only that app's files, adds `scope` to the matrix entry, retention counted per app, `deprecate --before <app>-v...` touches only that app); the download Lambda resolves `current`/`previous` per app, accepts per-app tags, and reports each app's own current in the status call. Additive, matrix FormatVersion 1 unchanged; suite tags (`v1.0.2-a.1`) behave as before.
- Download Lambda: new update-check call `GET ?update=1&app=&platform=&channel=stable|beta|any&current=&v=1` for the VCM mobile apps (additive, FormatVersion 1). Answers with the newest release containing the app on the chosen channel and whether it is newer than `current`.
- License-signing and order-fulfillment Lambdas read their secrets from SSM Parameter Store (standard SecureString, free) instead of AWS Secrets Manager; `tools/migrate_secrets_to_ssm.sh` copies existing values.

### Added

- `sitemap.xml` (written by `build_blog.py`) and `robots.txt`, so search engines find every public page.
- Live releases and rollbacks tell search engines which public pages changed (IndexNow, `src/indexnow.py`); the first one announces them all.
- Coming-soon site with product and blog sections.
- AWS deployment workflow (Terraform + S3/CloudFront via GitHub OIDC).
- Working-instructions housekeeping: `CLAUDE.md`, `Prompts/ToDo.md` and
  `Prompts/Done.md`, `Version.MD`, `ReleseNotes/`, `LICENSE`,
  `CONTRIBUTING.md`, this changelog.
- Password-gated alpha/beta downloads for the Server and MIDI Player: the
  password must equal the file's own SHA-256, hashed fresh from S3 on every
  request (never stored, never read from a checksums file), rate-limited
  per source IP. Stable-channel releases of those two apps are unaffected --
  still sold through whatever sales platform is eventually chosen.

### Fixed

- Deploy pipeline: the GitHub Actions deploy role was missing DynamoDB
  permissions for the new password-attempt rate-limit table, so
  `terraform apply` failed and the password-gated downloads feature never
  actually reached the site (the picker still showed the old ungated
  behavior and download requests errored instead of prompting for a
  password).

# Mobile: responsive layout, installable app (PWA) and Android app (TWA)

## 1. Responsive layout (checked 6 Dec 2026)
Checked in a 375 x 812 phone viewport against every screen (employee, manager, finance-style reports and all seven admin screens):
* No page-level sideways scrolling on any screen (document width equals viewport width).
* Navigation becomes a slide-in drawer under 980 px; the weekly grid becomes a day-by-day view with day tabs.
* Wide tables (People, Allocations, Audit) scroll sideways **inside their card** instead of reflowing into cards. Acceptable for review; card layouts for the two busiest tables are a possible later polish.
* Inputs are 16 px or larger (iPhone does not zoom in), and on touch devices buttons and inputs are at least 44 px tall.
* Notch and home-bar safe areas are respected when the app runs installed.
Not checked: real phones and tablets (only a browser emulation), landscape orientation, very small phones (320 px), Safari and Firefox.

## 2. PWA (installable web app) - built
What was added: `frontend/public/manifest.webmanifest`, icons (192, 512, maskable 512, Apple touch icon), `sw.js`, `offline.html`, theme-colour and Apple meta tags, Caddy headers (service worker and shell revalidated, hashed assets cached for a year, CSP `worker-src`/`manifest-src`).
* **Security design of the service worker:** it never caches `/api/`, `/admin/`, HTML pages or anything user-specific. It only caches content-hashed build files and an offline page. A signed-out or shared phone therefore holds no timesheet data in the cache.
* **Offline:** the app needs a connection to load and save. When offline you get a friendly "You are offline" page; there is no offline editing.
* **Install on Android (Chrome):** open the site, menu, "Install app" (or "Add to Home screen").
* **Install on iPhone (Safari):** open the site, Share, "Add to Home Screen".
* **Not verified:** the service worker could not be registered in the embedded test browser, so installability, the install prompt and the offline page must be checked on a real phone after deployment. Syntax check passed; the manifest loads and has three icons.
* Push notifications are not implemented (email only).

## 3. TWA (Android app from the Play Store) - not built, steps
A Trusted Web Activity is a thin Android wrapper around the PWA. It needs the PWA above, HTTPS, and a Google Play developer account (one-off fee).
1. On a laptop with Node and a JDK: `npx @bubblewrap/cli init --manifest https://samaya.xperimentor.science/manifest.webmanifest` (answer the prompts, choose a package id like `science.xperimentor.samaya`), then `npx @bubblewrap/cli build`. It creates a signing key; keep it and its password safe (never commit them).
2. Get the signing certificate's SHA-256 fingerprint (`bubblewrap fingerprint`, or Play Console "App signing" if Play signs the app).
3. Publish `/.well-known/assetlinks.json` from the site: put the file in `frontend/public/.well-known/assetlinks.json` with the package id and fingerprint, redeploy, and confirm it returns JSON (not the app's index page) at that URL. Without it the app shows a browser address bar.
4. Upload the `.aab` to Play Console. For an internal tool use the **Internal testing** track (up to 100 testers by email) or a private organisation listing.
5. iPhone has no TWA. Options: keep the PWA ("Add to Home Screen"), or wrap with Capacitor for the App Store (Apple developer account, review process).
For an internal tool the PWA alone is usually enough; do the TWA only if staff expect an app-store listing or managed-device distribution.

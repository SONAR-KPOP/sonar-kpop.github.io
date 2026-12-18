# Source-only repository policy
GitHub: source, small required registry config, tests, and deployment configuration only.
GitLab: second source backup.
Google Cloud Storage: private code bundles and data snapshots; not Git history.
Cloudflare R2/D1: service data, separate from GitHub.

Targets: warning at 500 MB reachable unique uncompressed Git blobs; reject new changes at 2 GB (well below the 4 GB management ceiling). Current tree maximum 200 MB, individual file maximum 10 MB. These are conservative CI estimates, not GitHub server-side quota. Require this check on main and prevent direct pushes, otherwise CI only detects changes after upload. Manage Actions artifact and cache retention independently. Keep Google Search Console verification file and OAuth logo. Never commit API keys, raw databases, collected media, backups, or data exports.

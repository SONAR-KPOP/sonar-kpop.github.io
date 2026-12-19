# Local-first backup and Cloudflare migration

The local Git repository is authoritative for source. Keep the SQLite database, raw data, exports and caches outside tracked source. GitLab is a source-only remote. Never commit credentials or generated production data. Existing GitHub workflows are historical, not part of this deployment plan.

## Local backup (Windows PowerShell)

From `D:\SONAR`:

```powershell
python scripts/local_backup.py --destination D:\SONAR-backups
```

The script refuses a dirty working tree rather than automatically committing unknown files. It records immutable KST date/commit tags, creates one full bundle per ISO week, and verifies an existing weekly bundle without overwriting it. New commits after a weekly bundle remain in local Git and GitLab (after push); they enter the next weekly bundle. Use a second physical disk for backup if available. Bundles contain local branches and tags, not untracked files or the SQLite database. Review what is tracked before running. No automatic deletions, pushes or database changes. Release example: `python scripts/local_backup.py --destination D:\SONAR-backups --version v0.1.0`. A release bundle is deduplicated by commit. Review weekly bundles periodically, retain four recent weekly copies once other backups are confirmed, and keep release copies. The default implementation does not delete anything.

Schedule with Windows Task Scheduler using Python's absolute executable path, script absolute path, destination, and a daily trigger. If the worktree is dirty, the task fails safely and must be rerun after committing. Tag creation is local only; push tags explicitly. Database backup is separate; use SQLite's online backup API when active.

## Cloudflare

Use a new preview project, never replace the existing recovery Worker. GitLab.com can be connected to Cloudflare Pages via Git integration. Select main, root `/`, output `dist`, and a Node version compatible with package.json (>=22.12). Build command: `node scripts/check-service-data.mjs && pnpm run build`. The guard deliberately blocks source-only cloud builds, because public/data is ignored in Git and the application needs it at runtime. Disable automatic production and preview builds after creating the project. With a Git-integrated Pages project, Wrangler can manually deploy a prebuilt directory once automatic deployments are disabled. For a first smoke test, extract the existing recovery preview ZIP locally and deploy only to the new project. It contains only a subset of data, not a full production deployment. Never use a real production project as the target. A later step must implement and verify independent service-data publishing before enabling automated UI deployment. Do not add SQLite files or generated data to GitLab to bypass the guard.

Cloudflare documentation: https://developers.cloudflare.com/pages/get-started/git-integration/ and https://developers.cloudflare.com/pages/configuration/branch-build-controls/ .

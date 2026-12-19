# Recovery and GitLab migration — 2026-12-12 KST

The initial commit contains the 1,161 source files from SONAR-e2f0b2f-source.tar.gz, excluding nothing from that supplied snapshot. This is a new Git history, not the original e2f0b2f commit or the 459-commit partial historical bundle. The original bundle and database were not supplied. Keep them separate and do not rewrite or force-push an existing remote.

The two HTML files in this directory are demo-only administrator prototypes. They are not connected to the production UI or a database. The PowerShell launcher is preserved as text because collectors.local_replay is absent from the recovered source. The Cloudflare preview archive is not part of Git; it contains a partial 2026-12-06 service snapshot (catalog: 650 groups, 1,920 members, 405 channels; latest: 72 items), not the complete 39,704-video input.

Authoritative data, backups, generated service data and secrets stay local. Existing config registry JSON, static geography and original tracked reports remain in the source baseline. GitLab CI runs a limited set of source-only Python regression tests; it does not collect or deploy. Legacy GitHub Actions files are preserved as historical references and do not run in GitLab. Some application URLs and collector code still refer to GitHub; migration of those paths and Cloudflare deployment is deferred until verified. Do not deploy this partial snapshot over a working service.

## Restore from the new Git bundle (PowerShell)

```powershell
 git clone --branch main .\SONAR-GitLab-recovery-20261212.bundle .\SONAR-local-recovered
 cd .\SONAR-local-recovered
 git remote set-url origin https://gitlab.com/sonar-kpop/sonar.git
 git remote -v
 git ls-remote origin
```

If the remote is accessible and empty (successful command with no refs), push `git push -u origin main` and `git push origin --tags`. If refs already exist, fetch and review the histories first; do not force push. Authenticate via Git Credential Manager/browser or SSH; never put tokens into the URL or source. Configure your own Git author identity locally for future commits. Date tags are lightweight references, not duplicate source archives. Keep the original recovery archives until a full restoration is verified.

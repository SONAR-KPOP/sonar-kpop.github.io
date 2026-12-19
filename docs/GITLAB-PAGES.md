# GitLab Pages recovery preview

Push the source changes to the default branch, or run a pipeline on that branch in Build > Pipelines. After the `sonar-pages` job succeeds, open Deploy > Pages for the actual HTTPS URL. The default unique domain may differ from `https://sonar-kpop.gitlab.io/sonar/`. Keep access restricted to project members until the owner chooses public access in Settings > General > Visibility, project features, permissions > Pages. The existing Cloudflare service is not modified.

The build copies four already-public JSON files from the Cloudflare recovery preview into the ephemeral runner, validates them and builds the existing Vite UI with a relative base. It does not upload SQLite, raw data, secrets or caches to Git. Pages artifacts contain the static site and the four public service JSON files. WebSub triggers and schedules do not deploy Pages. No YouTube API quota is consumed. The snapshot is partial: archive indexes, analysis datasets, and live refresh are not guaranteed; missing data is not synthesized. Cloudflare must serve the four JSON files during each build. If the source fails, the job fails rather than publishing a blank page.

Local inspection with an extracted preview ZIP (choose a fresh output directory):

```
node scripts/prepare-pages-data.mjs --from-directory /path/to/extracted/data --output /path/to/new-data
```

Runner, package download and actual Pages publication must be verified in GitLab. A private repository does not by itself guarantee private Pages access; check the Pages setting before sharing the URL. No additional deployment token is required for GitLab Pages.

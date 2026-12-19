"""Source-only daily tags and weekly full Git bundles, without pushing or pruning."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import tempfile
import sys

KST = timezone(timedelta(hours=9))

def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding='utf-8', errors='replace').stdout.strip()

def backup(repo, destination, version=None, now=None):
    repo = Path(git(repo, 'rev-parse', '--show-toplevel')).resolve()
    destination = Path(destination).resolve()
    if destination == repo or repo in destination.parents:
        raise ValueError('Backup destination must be outside the working repository.')
    if git(repo, 'status', '--porcelain', '--untracked-files=normal'):
        raise ValueError('Working tree is dirty; review and commit source changes first. No backup tag created.')
    branch = git(repo, 'symbolic-ref', '--short', 'HEAD')
    head = git(repo, 'rev-parse', 'HEAD')
    now = (now or datetime.now(KST)).astimezone(KST)
    daily = f'daily/{now:%Y-%m-%d}/{head[:12]}'
    tags = [daily]
    if version:
        tags.append(f'version/{version}')
    for tag in tags:
        git(repo, 'check-ref-format', f'refs/tags/{tag}')
        if git(repo, 'tag', '--list', tag) and git(repo, 'rev-list', '-n', '1', tag) != head:
            raise ValueError(f'Tag {tag} already points at a different commit.')
    for tag in tags:
        if not git(repo, 'tag', '--list', tag):
            git(repo, 'tag', tag, head)
    destination.mkdir(parents=True, exist_ok=True)
    year, week, _ = now.isocalendar()
    target = destination / f'SONAR-{year}-W{week:02d}.bundle'
    # Keep one regular bundle per week; optional version snapshots are separate.
    if version:
        # refs permit slashes, file names must not. use a commit-specific name.
        target = destination / f'SONAR-release-{head[:12]}.bundle'
    if target.exists():
        git(repo, 'bundle', 'verify', str(target))
        state = 'existing bundle verified (not overwritten)'
    else:
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            staged = Path(tmp) / target.name
            git(repo, 'bundle', 'create', str(staged), '--branches', '--tags')
            git(repo, 'bundle', 'verify', str(staged))
            # Atomic publication without replacing a pre-existing backup.
            import os
            os.link(staged, target)
        state = 'new bundle verified'
    line = f'{now.isoformat()} | {branch} | {head} | {", ".join(tags)} | {state}: {target.name}'
    with (destination / 'backup.log').open('a', encoding='utf-8') as log:
        log.write(line + '\n')
    return line

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--destination', required=True)
    parser.add_argument('--version')
    args = parser.parse_args()
    try:
        print(backup(args.repo, args.destination, args.version))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'Backup failed: {error}', file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError):
            print(error.stderr, file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())

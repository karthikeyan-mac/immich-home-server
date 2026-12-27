# Updating Immich

How this setup is updated, how often, and how to roll back.

## How often Immich releases

Stable releases come about every one to two weeks (about 20 between September and December 2026). Most are fixes, a feature release comes about monthly, and a new major version every few months (v3.0 in July 2026, v4.0 in December 2026). Release candidates (`-rc`) are published first and are never picked up by a pinned tag. Fixes follow a major release quickly: v4.0.0 (18 Dec) was followed by v4.0.1 on 21 Dec.

Check what is out: <https://github.com/immich-app/immich/releases>.

## How versions are pinned here

`~/immich/.env` has `IMMICH_VERSION=v4`. The server and machine-learning images use that tag, so `docker compose pull` stays on the v4 line (fixes and features) and never moves to v5 by itself. A major upgrade is a deliberate edit of that one line. Postgres (`ghcr.io/immich-app/postgres:...`) and Valkey are pinned in the compose file; Immich's release notes say when those must change too.

## Routine update (within the same major version): every 2 to 4 weeks

1. **Read the release notes** for every version between yours and the latest. Look for "breaking change", database or Postgres changes, and changed environment variables.
2. **Check the installed version** (read-only):
   ```zsh
   curl -s http://localhost:2283/api/server/version
   ```
3. **Make sure nothing big is running** (Administration → Jobs). Updating during a long face or thumbnail run is allowed, but the queue state lives in Redis and restarts can drop it (see [troubleshooting](troubleshooting.md)).
4. **Take a database dump first.** The built-in nightly dump goes to `UPLOAD_LOCATION/backups`; check that it has files, because on the original build it was once empty. A manual dump:
   ```zsh
   docker exec -t immich_postgres pg_dumpall --clean --if-exists --username=postgres | gzip > ~/immich-db-$(date +%F).sql.gz
   ls -lh ~/immich-db-*.sql.gz
   ```
   The photos themselves are not in the dump. The external-library folders are only read, never written.
5. **Update** (about a minute of downtime):
   ```zsh
   cd ~/immich
   docker compose pull
   docker compose up -d
   ```
6. **Check**:
   ```zsh
   docker compose ps                                  # all four containers healthy
   curl -s http://localhost:2283/api/server/version   # new version
   docker compose logs --since 10m immich-server | grep -iE "error|migrat" | tail
   ```
   Then open the site from the phone over the public URL and update the mobile app to the matching version (update the server first, the app second).
7. **Clean up** old images now and then: `docker image prune`.

## Major upgrade (v4 to v5, and so on)

1. Wait a few days after the release, then read the whole migration notice in the release notes.
2. Take a dump (step 4 above) and confirm the backup disk copy is current.
3. Edit `IMMICH_VERSION` in `~/immich/.env` (for example `v5`), then run the routine update.
4. After the update let any migration job finish (Administration → Jobs) before touching anything else.

## Rollback

1. Put the previous tag back in `.env` (for example `IMMICH_VERSION=v4.0.1`, an exact tag, not `v4`) and run `docker compose up -d`.
2. A database migration cannot always be undone. If the old version refuses to start, restore the dump taken before the update, following <https://docs.immich.app/administration/backup-and-restore>. The mounts in the compose and override files must match the ones used when the library was created, or the external-library paths will not resolve.

## Reminders

- Settings → Version Check (Administration) shows a notice in the web UI when a new release is out.
- Do not update unattended. A schema change while nobody is watching is the main risk, so there is no auto-update here.
- The VM (Caddy, WireGuard) is updated separately: `sudo apt update && sudo apt -y upgrade` monthly. Immich updates do not touch it.
- After an update, check that the album script still works with a dry run (they use the public API).

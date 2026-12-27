# Troubleshooting: what went wrong, and the fixes

| Symptom | Cause | Fix |
|---|---|---|
| `zsh: command not found: #` when pasting commands | Interactive zsh does not treat `#` as a comment | Skip the comment lines or paste without them. |
| Homebrew: "only supported on Apple Silicon" | **Intel Macs only.** Homebrew has dropped Intel Macs to an unsupported tier | Use OrbStack (direct download) and MacPorts; skip Homebrew. On Apple Silicon this does not happen. |
| `zsh: bad CPU type in executable` (Apple Silicon) | An Intel-only binary was run on an M-series Mac without Rosetta | Use an arm64 build; otherwise `softwareupdate --install-rosetta --agree-to-license`. Not hit in this build (untested on Apple Silicon). |
| `wg-quick: command not found` or `wg-quick` fails with a bash version error on Apple Silicon | The shell's `PATH` or the LaunchDaemon's `PATH` lacks `/opt/homebrew/bin`, or the script is running under macOS's bash 3.2 | Use the full path `/opt/homebrew/bin/wg-quick`, use `config/com.local.wg-quick.homebrew.plist`, and check `head -1 "$(which wg-quick)"` points at a Homebrew bash. Untested on Apple Silicon. |
| Container logs `exec format error` or a "platform (linux/amd64) does not match (linux/arm64)" warning (Apple Silicon) | An amd64-only image is being run on an arm64 Mac | Check for an arm64 tag; otherwise accept emulation (slow), or add `platform: linux/amd64` to that service. Immich's own images are multi-arch and unaffected. |
| MacPorts offered `docker-compose` 1.29.2 | MacPorts only has Compose v1 | OrbStack ships Docker and Compose v2. |
| `immich_postgres` restarting: "PGDATA is on 'fuseblk', not safe for PostgreSQL" | OrbStack shows Mac folders to containers as FUSE; Postgres refuses to run there | Use a named volume: `DB_DATA_LOCATION=pgdata` plus `pgdata:` under `volumes:` in the compose file; delete the empty `./postgres` folder. |
| Broken-image icons in the web UI right after the scan | Thumbnails not generated yet | Wait for the **Generate Thumbnails** queue to finish (Administration → Jobs), then hard-refresh. |
| A few failed thumbnail/face jobs: "not a known file format", "Output stream closed" | Some files are not what their name says. Found in this library: one QuickTime movie saved as `.JPG`, and two 0-byte `.JPG` files from 2012 (empty, nothing to recover). | Find them with the MIME-type scan under the table, rename the extension (`.MOV`) or remove/ignore the empty ones, rescan, then use the **Missing** button on the job to retry only what failed. |
| 200+ videos and a few photos have no thumbnail and no faces, but Jobs shows nothing waiting, active or failed | Queue state lives in Redis, which has no volume in the official compose file, and the whole stack was restarted mid-indexing, so pending jobs were most likely lost (not proven: the original logs were gone after the container was recreated). The files themselves are fine: `ffprobe` and `ffmpeg` read the affected `.MOV` files without errors. | Administration → Jobs → **Thumbnail Generation → Missing**, then **Face Detection → Missing**. These queue only assets that still lack output. Check the counts again with the SQL under the table. Anything that fails a second time is a genuine bad file, and its error is now in `docker compose logs immich-server`. |
| `Cannot connect to the Docker daemon` / `docker.sock: no such file` | OrbStack was not running (after a restart, and once more unprompted) | `open -a OrbStack`; enable Start at login and automatic login; add the keep-alive LaunchAgent (step 10). |
| `immich_server` crash-looping with `getaddrinfo EAI_AGAIN database` | Transient DNS failure inside Docker right after OrbStack restarted | Wait a minute; if it persists `docker compose down && docker compose up -d`. |
| Oracle wizard: "Shape VM.Standard.E2.1.Micro is not valid for image …" | An ARM (aarch64) or confidential-computing image was selected | Set the **shape first**, then pick the standard x86_64 Ubuntu image and check **View compatible shapes**. |
| Oracle "Automatically assign public IPv4" toggle would not switch on | Form state with the new subnet | Create the instance anyway and attach a reserved public IP afterwards on the VNIC; the subnet was already public. |
| Oracle default image was Ubuntu 20.04 | Old default | Choose 22.04 or 24.04. |
| "Replace boot volume" showed "No matches found" for images | That list only shows your own custom images, not Oracle's platform images | Terminate the empty VM (delete its boot volume) and create a new one with the right image. The reserved IP survives. |
| Reserved IP not offered when editing the IP | An ephemeral IP was still attached | Set **No public IP**, update, then edit again and attach the reserved IP. |
| `wg show` → "Unable to access interface wg0: Operation not permitted" | Needs root | `sudo wg show`. |
| VM to Mac: `curl … 10.8.0.2:2283` gave "Connection refused" | Immich container was down/restarting at the time | Check `docker compose ps` on the Mac; once healthy the same curl returns `{"res":"pong"}`. |
| Adding `ports: ["10.8.0.2:2283:2283"]` → "failed to bind host port … address already in use" | OrbStack already listens on port 2283 on all addresses | Not needed. Remove the extra port line from the override file. |
| Mac cannot `curl` its own tunnel address (timeout) | Normal behaviour for a host calling its own tunnel IP | Test from the VM instead. |
| Pasting a password into the chat | Typed into the wrong place | Type passwords only into the Terminal prompt; rotate any password that was pasted into a chat or an issue. |
| After reorganising folders on disk and rescanning, all albums and named people were gone | The moved files are new assets to Immich; the old ones went offline and were removed with their albums and face data | Reorganise first, rescan, wait for the face jobs, then re-run the album scripts and name the people again. |
| Editing a photo's location (or description, tags, rating) in Immich does not save | The photo folder is mounted `:ro`. Immich tries to write an `IMG_xxxx.JPG.xmp` sidecar next to the photo, fails (`Error creating file ... .xmp` in `docker logs immich_server`), and the edit is dropped without a warning in the UI. Tested in December 2026 | Decision: keep the mount read-only, so these edits are not possible. Option if that changes: remove `:ro` from the `/mnt/photos` line only (leave any OneDrive lines read-only) in `~/immich/docker-compose.override.yml` and run `docker compose up -d`. Immich then writes only new `.xmp` files next to edited photos, not the originals, and relies on the Time Machine/rsync copy of your photo folder against bugs. |
| A folder album appears twice with different years  | The folder name has no year, so the album year is the median photo year and it changed after photos were added | Put the year in the folder name, delete the stray album in Immich, re-run the script. |

### Diagnosing job problems (read-only commands)

Find files whose content does not match their extension (about 15 seconds for 21,000 files):

```zsh
cd ~/Pictures/MyPhotos
find . -type f \( -iname '*.jpg' -o -iname '*.jpeg' \) -print0 | xargs -0 file --mime-type -- | grep -v 'image/jpeg$'
find . -type f -size 0                       # zero-byte files
```

Count assets that have no thumbnail, and assets still waiting for face detection (queries only, nothing is changed):

```zsh
docker exec immich_postgres psql -U postgres -d immich -At -c "select a.type, count(*) from asset a where a.\"deletedAt\" is null and not exists (select 1 from asset_file f where f.\"assetId\"=a.id and f.type='thumbnail') group by 1;"
docker exec immich_postgres psql -U postgres -d immich -At -c "select count(*) filter (where \"facesRecognizedAt\" is null), count(*) from asset_job_status;"
```

Queue depth straight from Redis (`failed`, `active`, `wait` per queue):

```zsh
for q in thumbnailGeneration faceDetection smartSearch; do echo $q failed=$(docker exec immich_redis valkey-cli zcard immich_bull:$q:failed) wait=$(docker exec immich_redis valkey-cli llen immich_bull:$q:wait); done
```

Table and column names are from this Immich version and can change between releases.

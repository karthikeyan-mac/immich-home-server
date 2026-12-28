#!/usr/bin/env python3
"""Create one Immich album per named person and add that person's photos to it.

Album names start with a prefix ("Person - Alex") so they are not mixed up with the folder
albums you may have. Change it with --prefix.

It lists the named people with their photo counts and asks which ones you want. Nothing is made
for anyone you do not pick. To skip the question use --only "Name,Name", or --all for everyone.

Dry run by default: it only prints what it would do. Pass --apply to write.
Safe to re-run: albums are matched by exact name, and assets already in an
album are skipped (Immich reports them as duplicates).

Needs an Immich API key with these scopes:
  person.read, asset.read, album.read, album.create, albumAsset.create
Put it in the environment, never in this file:
  export IMMICH_API_KEY=...            # then run this script
  export IMMICH_URL=http://localhost:2283   # optional, this is the default

Only the Python standard library is used.
"""
import argparse
import json
import os
import shlex
import sys
import urllib.error
import urllib.request

URL = os.environ.get("IMMICH_URL", "http://localhost:2283").rstrip("/")
KEY = os.environ.get("IMMICH_API_KEY", "")


def call(method, path, body=None, query=""):
    req = urllib.request.Request(
        f"{URL}/api{path}{query}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"x-api-key": KEY, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path} failed: HTTP {e.code} {e.read().decode()[:200]}")


def named_people():
    page, out = 1, []
    while True:
        d = call("GET", "/people", query=f"?page={page}&size=500")
        out += [p for p in d["people"] if p.get("name", "").strip()]
        if not d.get("hasNextPage"):
            return out
        page += 1


def asset_ids(search_filter):
    """Every asset id that matches an Immich search filter, following the result pages."""
    ids, cursor = [], None
    while True:
        body = {"filter": search_filter, "size": 1000}
        if cursor:
            body["cursor"] = cursor
        d = call("POST", "/search/metadata", body)["assets"]
        ids += [a["id"] for a in d["items"]]
        cursor = d.get("nextCursor")
        if not cursor:
            return ids


def parse_choice(text, count):
    """Turn "1,3,5-8" or "all" into list positions (from 0). Raises ValueError on anything else."""
    if text.strip().lower() == "all":
        return list(range(count))
    picked = set()
    for part in text.replace(",", " ").split():
        first, dash, last = part.partition("-")
        lo = int(first)
        hi = int(last) if dash else lo
        if not 1 <= lo <= hi <= count:
            raise ValueError(part)
        picked.update(range(lo - 1, hi))
    return sorted(picked)


def choose(people, albums, prefix):
    """Show a numbered list of (person, asset ids) and return the ones picked."""
    print()
    for n, (p, assets) in enumerate(people, 1):
        note = "  (album exists)" if prefix + p["name"] in albums else ""
        print(f"{n:4}. {p['name']}  -  {len(assets)} photos{note}")
    while True:
        try:
            text = input("\nWhich people? Numbers like 1,3,5-8, or 'all'. Enter to quit: ")
        except (EOFError, KeyboardInterrupt):
            sys.exit("\nNothing chosen.")
        try:
            picked = parse_choice(text, len(people))
        except ValueError:
            print(f"Use numbers from 1 to {len(people)}.")
            continue
        if not picked:
            sys.exit("Nothing chosen.")
        return [people[i] for i in picked]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="really create albums and add photos")
    ap.add_argument("--prefix", default="Person - ",
                    help='album name prefix so person albums are easy to tell apart (default "Person - ")')
    ap.add_argument("--min-photos", type=int, default=5, help="skip people with fewer photos (default 5)")
    ap.add_argument("--only", default="", help="comma-separated person names to process, without asking")
    ap.add_argument("--all", action="store_true", help="process every named person, without asking")
    a = ap.parse_args()
    if not KEY:
        sys.exit("Set IMMICH_API_KEY in the environment first.")

    if not (a.only or a.all or sys.stdin.isatty()):
        sys.exit("No terminal to ask in: pass --only \"Name,Name\" or --all.")

    only = {n.strip().lower() for n in a.only.split(",") if n.strip()}
    albums = {x["albumName"]: x["id"] for x in call("GET", "/albums")}
    mode = "APPLY" if a.apply else "DRY RUN (no changes)"
    print(f"{mode}: {URL}")

    people = []
    for p in named_people():
        if only and p["name"].lower() not in only:
            continue
        assets = asset_ids({"personIds": {"any": [p["id"]]}})
        if len(assets) < a.min_photos:
            print(f"skip   {a.prefix + p['name']}: only {len(assets)} photos")
            continue
        people.append((p, assets))
    if not people:
        sys.exit("No matching named people.")
    people.sort(key=lambda x: x[0]["name"].lower())
    if not (a.only or a.all):
        people = choose(people, albums, a.prefix)

    for p, assets in people:
        name = a.prefix + p["name"]
        exists = name in albums
        if exists:
            have = set(asset_ids({"albumIds": {"any": [albums[name]]}}))
            assets = [i for i in assets if i not in have]
            if not assets:
                print(f"same   {name}: nothing new ({len(have)} already in album)")
                continue
            print(f"update {name}: +{len(assets)} new photos ({len(have)} already in album)")
        else:
            print(f"create {name}: {len(assets)} photos")
        if not a.apply:
            continue
        if not exists:
            # Creating with assetIds in one call; 1000 per request keeps bodies small.
            album = call("POST", "/albums", {"albumName": name, "assetIds": assets[:1000]})
            albums[name] = album["id"]
            rest = assets[1000:]
        else:
            rest = assets
        added = skipped = 0
        for i in range(0, len(rest), 1000):
            for r in call("PUT", f"/albums/{albums[name]}/assets", {"ids": rest[i:i + 1000]}):
                if r.get("success"):
                    added += 1
                else:
                    skipped += 1  # already in the album
        print(f"       added {added}, already present {skipped}")

    if not a.apply:
        names = ",".join(dict.fromkeys(p["name"] for p, _ in people))
        again = "--all" if a.all else f"--only {shlex.quote(names)}"
        if a.prefix != "Person - ":
            again += f" --prefix {shlex.quote(a.prefix)}"
        if a.min_photos != 5:
            again += f" --min-photos {a.min_photos}"
        print(f"\nNothing was changed. To create these: python3 {shlex.quote(sys.argv[0])} --apply {again}")


if __name__ == "__main__":
    main()

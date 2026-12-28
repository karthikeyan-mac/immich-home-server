#!/usr/bin/env python3
"""Tidy photo folders on disk: clean names, grouped by type.

Dry run by default: prints the plan and checks it. Pass --apply to rename/move.
Keep every move inside its top folder, so the Immich import paths do not change.

Safety:
  * every move is a plain rename on the same disk (no copying, instant);
  * it refuses to run if a source is missing, a destination exists, or a folder
    on disk has no entry in the plan (nothing is silently left behind);
  * each move is appended to an undo script in your home folder
    (~/organize-undo-<timestamp>.sh) so the whole run can be reversed;
  * do not run it during an Immich scan; after applying, scan the library again
    (see README).

Edit the PLAN table to change names. Keys are paths relative to ROOT.
Subfolders move together with their folder and keep their names unless they
have their own entry (renames inside a folder are done before the folder moves).
"""
import argparse
import os
import shlex
import sys
import time

ROOT = os.path.expanduser(os.environ.get("PHOTOS_ROOT", "~/Pictures/MyPhotos"))

# Example entries: replace them with your own folders before running.
PLAN = {
    "Albums/beach": "Albums/Trips/Beach",
    "Albums/Lake May 18": "Albums/Trips/2018-05 Lake",
    **{f"Albums/NewYear{y}": f"Albums/Festivals/New Year {y}" for y in (2019, 2020)},
    "Albums/Sam/bday1": "Albums/Sam/1st Birthday",
    "Albums/Sam": "Albums/Family/Sam",
}

# The top folders under ROOT that the plan covers, taken from the plan itself.
TOPS = sorted({k.split("/")[0] for k in PLAN})


def visible_entries(rel):
    return sorted(e for e in os.listdir(os.path.join(ROOT, rel)) if not e.startswith("."))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="really rename and move")
    a = ap.parse_args()

    problems = []
    # Every entry directly inside a top folder must be covered.
    for top in TOPS:
        for e in visible_entries(top):
            rel = f"{top}/{e}"
            if rel not in PLAN and not any(k.startswith(rel + "/") for k in PLAN):
                problems.append(f"no plan entry for {rel}")
    # Sources must exist, destinations must be free and unique.
    seen = {}
    for src, dst in PLAN.items():
        if not os.path.exists(os.path.join(ROOT, src)):
            problems.append(f"missing source {src}")
        if dst in seen:
            problems.append(f"two sources for {dst}: {seen[dst]} and {src}")
        seen[dst] = src
    # A destination may only clash with an existing path that is itself being moved away.
    for src, dst in PLAN.items():
        if os.path.exists(os.path.join(ROOT, dst)) and dst not in PLAN and dst != src:
            problems.append(f"destination already exists: {dst}")

    # Deepest sources first, so parents are still where the plan says they are.
    order = sorted(PLAN, key=lambda k: -k.count("/"))
    print(f"{'APPLY' if a.apply else 'DRY RUN (no changes)'}: {ROOT}")
    for src in order:
        print(f"  {src}  ->  {PLAN[src]}")
    print(f"{len(PLAN)} moves")
    if problems:
        print("\nPROBLEMS (nothing will be changed):")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    if not a.apply:
        return

    undo = os.path.join(os.path.expanduser("~"), f"organize-undo-{time.strftime('%Y%m%d-%H%M%S')}.sh")
    done = []
    for src in order:
        dst = PLAN[src]
        os.makedirs(os.path.dirname(os.path.join(ROOT, dst)), exist_ok=True)
        os.rename(os.path.join(ROOT, src), os.path.join(ROOT, dst))
        # Newest move first: a parent folder has to be moved back before what is inside it.
        done.insert(0, f"mv {shlex.quote(os.path.join(ROOT, dst))} {shlex.quote(os.path.join(ROOT, src))}\n")
        with open(undo, "w") as u:
            u.write("#!/bin/zsh\n# Reverses organize-folders.py, run from any directory.\n")
            u.writelines(done)
    print(f"done. Undo script: {undo}")


if __name__ == "__main__":
    main()

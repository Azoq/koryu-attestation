#!/usr/bin/env python3
"""Independently verify a Koryu attestation day.

Usage:
    python verify.py YYYY-MM-DD
    python verify.py --position <commit>

Reads reveals/<date>.json (the revealed payload: the board + dial Koryu
published) and chain/<date>.json (the commitment Koryu published and
timestamped that day), recomputes the chained hash, and checks they match.
Standard library only, so anyone can audit the record without trusting Koryu
or installing anything.

The second form checks a closed position (positions/<commit>.json): that the
published opening hashes to its commitment, and that the commitment sits in
the revealed payload of every day from first_date to last_date.

To also verify the timestamp, install the OpenTimestamps client and run:
    ots verify chain/<date>.json.ots
"""
import hashlib
import json
import sys
from pathlib import Path

# Genesis prev_hash for the first day. Recompute it yourself:
# SHA256("koryu-attestation/v1").
GENESIS_PREIMAGE = b"koryu-attestation/v1"
GENESIS = hashlib.sha256(GENESIS_PREIMAGE).hexdigest()

ROOT = Path(__file__).resolve().parent


def canonical(payload: dict) -> bytes:
    """Deterministic serialization: compact JSON, sorted keys, UTF-8. Every
    number in the payload is stored as a string, so this is byte-for-byte
    reproducible in any language (no float-formatting drift)."""
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def chain_hash(payload: dict, prev_hash: str) -> str:
    """H[t] = SHA256( canonical(payload) || '|' || H[t-1] )."""
    return hashlib.sha256(
        canonical(payload) + b"|" + prev_hash.encode("ascii")
    ).hexdigest()


def verify_day(date: str) -> bool:
    commit = json.loads((ROOT / "chain" / f"{date}.json").read_text("utf-8"))
    reveal = json.loads((ROOT / "reveals" / f"{date}.json").read_text("utf-8"))
    payload = reveal["payload"]
    prev_hash = commit["prev_hash"]
    recomputed = chain_hash(payload, prev_hash)
    ok = recomputed == commit["commit_hash"]
    print(f"date         {date}")
    print(f"prev_hash    {prev_hash}")
    print(f"commit_hash  {commit['commit_hash']}")
    print(f"recomputed   {recomputed}")
    print(
        "RESULT       "
        + ("OK - payload matches the timestamped commitment"
           if ok else "MISMATCH - the record was altered")
    )
    return ok


def verify_position(commit: str) -> bool:
    """A closed position. Open positions are committed as a hash only:
    commit = SHA256( canonical({sleeve, sym, entryPx, amountUsd, nonce}) ).
    The opening is published here once the position has closed."""
    rec = json.loads((ROOT / "positions" / f"{commit}.json").read_text("utf-8"))
    opening = rec["opening"]
    recomputed = hashlib.sha256(canonical(opening)).hexdigest()
    ok = recomputed == rec["commit"] == commit
    print(f"position     {opening['sleeve']} {opening['sym']} "
          f"entry {opening['entryPx']} amount {opening['amountUsd']}")
    print(f"commit       {commit}")
    print(f"recomputed   {recomputed}")
    found = missing = pending = 0
    for p in sorted((ROOT / "chain").glob("*.json")):
        date = p.stem
        if date == "example" or not rec["first_date"] <= date <= rec["last_date"]:
            continue
        rf = ROOT / "reveals" / f"{date}.json"
        if not rf.exists():
            pending += 1            # committed, not revealed yet
            continue
        commits = json.loads(rf.read_text("utf-8"))["payload"].get(
            "positionCommits", {}).get(opening["sleeve"], [])
        if commit in commits:
            found += 1
        else:
            missing += 1
            print(f"NOT IN       {date}")
    print(f"days         {rec['first_date']} to {rec['last_date']}: "
          f"in {found} revealed payload(s), {pending} not revealed yet")
    ok = ok and missing == 0 and found > 0
    print(
        "RESULT       "
        + ("OK - the opening matches its commitment on every revealed day"
           if ok else "MISMATCH - the opening does not match the record")
    )
    return ok


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--position":
        sys.exit(0 if verify_position(sys.argv[2]) else 1)
    if len(sys.argv) != 2:
        print(__doc__)
        print(f"genesis = {GENESIS}")
        sys.exit(2)
    sys.exit(0 if verify_day(sys.argv[1]) else 1)

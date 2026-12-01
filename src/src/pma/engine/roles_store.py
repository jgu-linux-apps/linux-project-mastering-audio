"""Vocal role memory (1.1.0 stage 3) – user-confirmed roles stored in the project, bound to the audio material.

A role entry is ONLY ever a decision of the user (SMART suggestions are never stored here):
    dict(role="LEAD_PRIMARY" …, source="user", fp=dict(size, mtime_ns, sha1), state="ok" | "changed" | "unverified")
Fingerprint, two levels (no app version inside – updating PMA never invalidates a role):
    fast   – size + mtime_ns + ctime_ns + inode: all equal -> the same file, nothing read. ctime is set by the kernel
             on every write and cannot be set back with touch/utime, so a same-size swap with a restored mtime
             is still noticed (then the hash decides)
    strong – SHA-1 of the whole content: computed when the role is set and only when the fast check differs
Verification never drops a role: a changed / unreadable file keeps the entry with state "changed" / "unverified",
which is not passed to SMART as a confirmed role until the user decides (stages 4–5).
"""
import hashlib
import os
import uuid

ROLE_NAMES = ("LEAD_PRIMARY", "LEAD_SECONDARY", "DOUBLE", "ADLIB", "BACKING", "CHORUS", "UNCERTAIN")
OK, CHANGED, UNVERIFIED = "ok", "changed", "unverified"
_CHUNK = 1 << 20


def new_id():
    """Stable track identity: random, never derived from position, name or content."""
    return uuid.uuid4().hex[:16]


def _fast(path):
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def _meta(path):
    st = os.stat(path)
    return dict(size=st.st_size, mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns, ino=st.st_ino)


def content_hash(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            b = f.read(_CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def fingerprint(path):
    m = _meta(path)
    return dict(m, sha1=content_hash(path))


def make(role, path):
    """A new user role entry for the file at path. -> dict, or None for an unknown role name."""
    role = str(role or "").upper()
    if role not in ROLE_NAMES:
        return None
    try:
        fp = fingerprint(path)
        state = OK
    except OSError:
        fp, state = None, UNVERIFIED
    return dict(role=role, source="user", fp=fp, state=state)


def clean(entry):
    """Entry read from a project file -> a valid entry or None (unknown role / foreign source are dropped)."""
    if not isinstance(entry, dict) or entry.get("source") != "user" or str(entry.get("role", "")).upper() not in ROLE_NAMES:
        return None
    fp = entry.get("fp") if isinstance(entry.get("fp"), dict) else None
    if fp and not (isinstance(fp.get("size"), int) and isinstance(fp.get("sha1"), str)):
        fp = None
    state = entry.get("state") if entry.get("state") in (OK, CHANGED, UNVERIFIED) else UNVERIFIED
    return dict(role=str(entry["role"]).upper(), source="user", fp=fp, state=state if fp else UNVERIFIED)


def verify(entry, path):
    """Re-check an entry against the file now at path. -> new entry (never None for a valid entry).
    The fast check passes -> unchanged; otherwise the content hash decides (same content -> ok, fast fields
    refreshed; different -> changed). No fingerprint or unreadable file -> unverified. A "changed" entry stays
    changed even if the content later matches again only when the user re-confirms (stage 4)."""
    if not entry:
        return entry
    e = dict(entry)
    fp = e.get("fp")
    if not fp:
        e["state"] = UNVERIFIED
        return e
    try:
        m = _meta(path)
    except OSError:
        e["state"] = UNVERIFIED
        return e
    size = m["size"]
    if e.get("state") == CHANGED:
        return e
    if all(fp.get(k) == m[k] for k in ("size", "mtime_ns", "ctime_ns", "ino")):   # missing ctime/ino -> hash once
        e["state"] = OK
        return e
    if size != fp.get("size"):
        e["state"] = CHANGED
        return e
    try:
        same = content_hash(path) == fp.get("sha1")
    except OSError:
        e["state"] = UNVERIFIED
        return e
    if same:
        e["fp"] = dict(fp, mtime_ns=m["mtime_ns"], ctime_ns=m["ctime_ns"], ino=m["ino"])   # same content: refresh
        e["state"] = OK
    else:
        e["state"] = CHANGED
    return e


def match_orphan(orphans, path):
    """A file being added: is it the SAME content as a remembered role of a track whose file went missing
    (moved / renamed on disk)? Size first (no read), then the content hash. -> index in orphans or None.
    Never matches by name, position or duration."""
    if not orphans:
        return None
    try:
        size, _mt = _fast(path)
    except OSError:
        return None
    cand = [i for i, o in enumerate(orphans) if (o.get("role") or {}).get("fp") and o["role"]["fp"].get("size") == size]
    if not cand:
        return None
    try:
        h = content_hash(path)
    except OSError:
        return None
    hits = [i for i in cand if orphans[i]["role"]["fp"].get("sha1") == h]
    return hits[0] if len(hits) == 1 else None          # two remembered tracks with identical content: ambiguous


def engine_role(entry):
    """Entry -> role for balance.plan manual_roles, only when confirmed and verified; else None."""
    if entry and entry.get("state") == OK and entry.get("source") == "user":
        return entry["role"]
    return None

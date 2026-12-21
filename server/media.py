"""Offer-scoped, no-store image service. Mutations use the caller's BEGIN IMMEDIATE."""
import hashlib
import re
import time

if __package__:
    from .catalog_store import Problem
else:
    from catalog_store import Problem

SCHEMA = """
CREATE TABLE IF NOT EXISTS media_blobs (
  sha256 TEXT PRIMARY KEY, mime TEXT NOT NULL, width INTEGER NOT NULL CHECK(width>0),
  height INTEGER NOT NULL CHECK(height>0), payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS media_assets (
  asset TEXT PRIMARY KEY, sha256 TEXT NOT NULL REFERENCES media_blobs,
  kind TEXT NOT NULL, author TEXT NOT NULL, source TEXT NOT NULL,
  license TEXT NOT NULL, terms TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('approved','quarantine','revoked')),
  reviewed_by TEXT NOT NULL, reviewed_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS media_releases (
  version INTEGER PRIMARY KEY, actor TEXT NOT NULL, published_at INTEGER NOT NULL,
  action TEXT NOT NULL, reason TEXT NOT NULL, offer_id TEXT REFERENCES menu_offers,
  before TEXT REFERENCES media_assets, after TEXT REFERENCES media_assets
);
CREATE TABLE IF NOT EXISTS offer_media (
  offer_id TEXT NOT NULL REFERENCES menu_offers, position INTEGER NOT NULL DEFAULT 0,
  asset TEXT REFERENCES media_assets, revision INTEGER NOT NULL REFERENCES media_releases,
  PRIMARY KEY (offer_id,position)
);
CREATE INDEX IF NOT EXISTS media_by_asset ON offer_media(asset);
"""


def version(conn):
    return conn.execute("SELECT coalesce(max(version),0) FROM media_releases").fetchone()[0]


def licensed(asset):
    """Fail closed on missing author, unknown license or unrelated terms URL."""
    if (asset["kind"] != "同款参考" or not asset["author"].strip()
            or not asset["source"].startswith("https://commons.wikimedia.org/wiki/File:")):
        return False
    label = asset["license"]
    if label == "Public domain":
        return asset["terms"] == asset["source"]
    if label == "CC0":
        return asset["terms"] == "https://creativecommons.org/publicdomain/zero/1.0/deed.en"
    grant = re.fullmatch(r"CC (BY(?:-SA)?) ([234]\.0)", label)
    return bool(grant and asset["terms"].rstrip("/") ==
                f"https://creativecommons.org/licenses/{grant[1].lower()}/{grant[2]}")


def inventory(conn, offer_id):
    """Internal migration record. Never return quarantined metadata to a public caller."""
    row = conn.execute("""SELECT a.*, m.revision, b.width, b.height, b.mime
        FROM offer_media m LEFT JOIN media_assets a ON m.asset=a.asset
        LEFT JOIN media_blobs b ON b.sha256=a.sha256
        WHERE m.offer_id=? AND m.position=0""", (offer_id,)).fetchone()
    if row and row["asset"]:
        return dict(row)
    return dict(kind="缺图", asset=None, sha256=None, status="withdrawn" if row else "missing",
                revision=row["revision"] if row else 0)


def lookup(conn, offer_id):
    row = inventory(conn, offer_id)
    if row["status"] != "approved" or not licensed(row):
        return None
    if conn.execute("SELECT 1 FROM menu_retired WHERE offer_id=?", (offer_id,)).fetchone():
        return None
    result = {k: row[k] for k in ("kind", "author", "source", "license", "terms", "sha256",
                                  "width", "height", "revision", "asset")}
    result["url"] = f"/v2/media/{offer_id}/{row['revision']}/{row['sha256']}"
    return result


def fetch(conn, path):
    match = re.fullmatch(r"/v2/media/([A-Za-z0-9_-]{1,128})/[0-9]+/[0-9a-f]{64}", path)
    photo = lookup(conn, match[1]) if match else None
    if photo and photo["url"] == path:
        row = conn.execute("""SELECT b.mime, b.payload FROM media_blobs b
            JOIN media_assets a ON b.sha256=a.sha256 JOIN offer_media o ON o.asset=a.asset
            WHERE o.offer_id=? AND o.position=0 AND o.revision=? AND b.sha256=?
            AND a.status='approved'""", (match[1], photo["revision"], photo["sha256"])).fetchone()
        if row and hashlib.sha256(row["payload"]).hexdigest() == photo["sha256"]:
            return row["mime"], row["payload"]
    raise Problem(404, "image_unavailable")


def _authorize(conn, actor, offer_id):
    place = conn.execute("""SELECT p.campus FROM menu_offers o JOIN menu_windows w ON o.window_id=w.id
        JOIN menu_places p ON w.place_id=p.id WHERE o.id=?""", (offer_id,)).fetchone()
    if not place:
        raise Problem(404, "unknown_offer")
    if not conn.execute("""SELECT 1 FROM users u JOIN menu_scopes s ON u.name=s.owner
                            WHERE u.role='maintainer' AND u.name=? AND s.campus=?""",
                        (actor, place[0])).fetchone():
        raise Problem(403, "forbidden")


def history(conn, actor, offer_id):
    _authorize(conn, actor, offer_id)
    return [dict(row) for row in conn.execute("""SELECT * FROM media_releases
            WHERE offer_id=? OR action='import' OR (action='revoke' AND before IN
                (SELECT asset FROM offer_media WHERE offer_id=? UNION
                 SELECT before FROM media_releases WHERE offer_id=?))
            ORDER BY version DESC""", (offer_id, offer_id, offer_id))]


def _release(conn, actor, offer_id, before, after, action, base, reason, preview):
    if not conn.in_transaction:
        raise RuntimeError("media mutation requires a transaction")
    if type(base) is not int or base != version(conn):
        raise Problem(409, "stale_media", media_version=version(conn))
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 240:
        raise Problem(400, "media_reason_required")
    info = dict(version=base+1, actor=actor, offer_id=offer_id, action=action,
                before=before, after=after, reason=reason, preview=preview)
    if not preview:
        conn.execute("""INSERT INTO media_releases
            VALUES(:version,:actor,:at,:action,:reason,:offer_id,:before,:after)""",
                     dict(info, at=int(time.time())))
    return info


def change(conn, actor, offer_id, asset, base, reason, *, preview=False, rollback=False):
    """Use an authenticated actor. A withdrawal leaves a tombstone for re-import."""
    _authorize(conn, actor, offer_id)
    current = inventory(conn, offer_id)
    before = current["asset"]
    if rollback:
        previous = conn.execute("SELECT before FROM media_releases WHERE offer_id=? AND version=?",
                                (offer_id, current["revision"])).fetchone()
        if not previous:
            raise Problem(409, "no_change_to_undo")
        asset = previous[0]
    if asset is not None:
        row = conn.execute("SELECT * FROM media_assets WHERE asset=?", (asset,)).fetchone()
        if not row:
            raise Problem(404, "unknown_asset")
        if row["status"] != "approved" or not licensed(row):
            raise Problem(403, "unapproved_asset")
    if asset == before and base == version(conn):
        raise Problem(409, "unchanged_media")
    action = "rollback" if rollback else ("replace" if asset else "withdraw")
    info = _release(conn, actor, offer_id, before, asset, action, base, reason, preview)
    if not preview:
        conn.execute("""INSERT INTO offer_media(offer_id,asset,revision) VALUES(?,?,?)
            ON CONFLICT(offer_id,position) DO UPDATE SET asset=excluded.asset,revision=excluded.revision""",
                     (offer_id, asset, info["version"]))
    return info


def revoke_asset(conn, actor, asset, base, reason, *, preview=False):
    """A rights withdrawal blocks every use, including a later rollback to the asset."""
    offers = [r[0] for r in conn.execute("""SELECT offer_id FROM offer_media WHERE asset=?
        UNION SELECT offer_id FROM media_releases WHERE before=? AND offer_id IS NOT NULL""",
                                         (asset, asset))]
    if not offers:
        raise Problem(404, "unbound_asset")
    for offer in offers:
        _authorize(conn, actor, offer)
    if conn.execute("SELECT status FROM media_assets WHERE asset=?", (asset,)).fetchone()[0] != "approved":
        raise Problem(409, "asset_not_published")
    info = _release(conn, actor, None, asset, None, "revoke", base, reason, preview)
    if not preview:
        conn.execute("""UPDATE media_assets SET status='revoked',reviewed_by=?,reviewed_at=?
                        WHERE asset=?""", (actor, int(time.time()), asset))
    return dict(info, offers=offers)

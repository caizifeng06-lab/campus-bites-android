"""Offer-scoped photo grants and wrong-image reports. Use the request transaction."""
import base64
import binascii
import hashlib
import re

if __package__:
    from . import catalog_store as store, media, policy, public_api
else:
    import catalog_store as store
    import media
    import policy
    import public_api

Problem = store.Problem
MAX_BYTES = 1024 * 1024
BASE = "/v2/media-changes"
TARGET = """SELECT o.id,o.revision,o.spec,p.id placeId,p.campus,p.name place,
    CASE WHEN json_extract(o.seed,'$.kind')='校内' THEN w.id END windowId,
    w.stall,d.name,json_extract(o.seed,'$.kind') kind,r.offer_id retired
    FROM menu_offers o JOIN menu_windows w ON w.id=o.window_id
    JOIN menu_places p ON p.id=w.place_id JOIN menu_dishes d ON d.id=o.dish_id
    LEFT JOIN menu_retired r ON r.offer_id=o.id"""


def require(ok, code="bad_media"):
    if not ok:
        raise Problem(400, code)


def jpeg(encoded):
    """Accept bounded, single-scan baseline JPEG. Strip every APP and comment block.

    This checks the container. An independent reviewer still has to decode and
    inspect the original and supplied variants before they may go live.
    """
    require(isinstance(encoded, str) and len(encoded) <= 2 * MAX_BYTES)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise Problem(400, "bad_image") from None
    require(0 < len(raw) <= MAX_BYTES and raw[:2] == b"\xff\xd8" and raw[-2:] == b"\xff\xd9")
    output = bytearray(raw[:2])
    i = 2
    frame = None
    markers = set()
    while i + 4 <= len(raw):
        require(raw[i] == 255)
        tag = raw[i+1]
        size = int.from_bytes(raw[i+2:i+4], "big")
        end = i + 2 + size
        require(2 <= size and end <= len(raw))
        if 224 <= tag <= 239 or tag == 254:
            i = end
            continue
        require(tag in (192, 196, 218, 219, 221))
        output.extend(raw[i:end])
        if tag == 192:
            require(not frame and size >= 11 and raw[i+4] == 8)
            w = int.from_bytes(raw[i+7:i+9], "big")
            h = int.from_bytes(raw[i+5:i+7], "big")
            count = raw[i+9]
            require(0 < w <= 2048 and 0 < h <= 2048 and count in (1, 3) and size == 8+count*3)
            frame = w, h, count
        if tag == 218:
            require(frame and {196, 219} <= markers and size == 6+2*frame[2]
                    and raw[i+4] == frame[2] and end < len(raw)-2)
            # Inside this one entropy scan only byte stuffing and restart
            # markers are permitted. Appended files and later EXIF are rejected.
            scan = raw[end:-2]
            require(not re.search(rb"\xff(?![\x00\xd0-\xd7])", scan))
            output.extend(raw[end:])
            return frame[0], frame[1], bytes(output)
        markers.add(tag)
        i = end
    raise Problem(400, "bad_image")


def _upload(c, key, photo, now):
    fields = {"kind","author","license","consent","capturedAt","validUntil","jpeg"}
    require(type(photo) is dict and set(photo) in (fields, fields | {"variants"}))
    require(photo["kind"] == "本店实拍" and photo["license"] == "作者授权" and photo["consent"] is True,
            "consent_required")
    author = store.field(photo["author"], 32)
    require("<" not in author and ">" not in author)
    taken, end = photo["capturedAt"], photo["validUntil"]
    require(media.valid_grant_time(taken, now, end), "invalid_grant_time")
    variants = photo.get("variants", [])
    require(type(variants) is list and len(variants) <= 2)
    images = [jpeg(s) for s in [photo["jpeg"], *variants]]
    require(sum(len(data) for _,_,data in images) <= MAX_BYTES, "image_too_large")
    width, height, _ = images[0]
    require(len({w for w,_,_ in images}) == len(images))
    for w, h, _ in images[1:]:
        require(w < width and h < height and abs(w*height-h*width) <= max(width,height), "bad_variant")
    asset = "grant_"+key
    for index, (w,h,data) in enumerate(images):
        sha = hashlib.sha256(data).hexdigest()
        c.execute("INSERT OR IGNORE INTO media_blobs VALUES(?,'image/jpeg',?,?,?)", (sha,w,h,data))
        if index == 0:
            c.execute("""INSERT INTO media_assets VALUES(?,?,'本店实拍',?,'用户自摄',
                      '作者授权','仅授权食间展示','quarantine','',0)""", (asset,sha,author))
        else:
            c.execute("INSERT INTO media_variants VALUES(?,?)", (asset,sha))
    return asset, taken, end


def _discard(c, asset):
    hashes = [row[0] for row in c.execute("""SELECT sha256 FROM media_assets WHERE asset=?
        UNION SELECT sha256 FROM media_variants WHERE asset=?""", (asset,asset))]
    c.execute("DELETE FROM media_variants WHERE asset=?", (asset,))
    c.execute("DELETE FROM media_assets WHERE asset=? AND status='quarantine'", (asset,))
    for sha in hashes:
        c.execute("""DELETE FROM media_blobs WHERE sha256=?
            AND NOT EXISTS(SELECT 1 FROM media_assets WHERE sha256=?)
            AND NOT EXISTS(SELECT 1 FROM media_variants WHERE sha256=?)""", (sha,sha,sha))


def _target(c, offer):
    row = c.execute(TARGET+" WHERE o.id=?", (offer,)).fetchone()
    if not row:
        raise Problem(404, "unknown_offer")
    result = dict(row)
    if not result["stall"] or store.AMBIGUOUS.search(result["stall"]):
        result["windowId"] = None
    return result


def _check(c, target, base, revision):
    require(type(base) is int and type(revision) is int)
    if target["retired"]:
        raise Problem(404, "offer_gone")
    if target["revision"] != revision:
        raise Problem(409, "changed", revision=target["revision"])
    if base != media.version(c):
        raise Problem(409, "stale_media", media_version=media.version(c))


def _can_review(c, user, row, target):
    if user["name"] == row["owner"] or user["role"] != "maintainer":
        return False
    if not c.execute("SELECT 1 FROM menu_scopes WHERE owner=? AND campus=?",
                     (user["name"],target["campus"])).fetchone():
        return False
    # Different request IDs can address the same binding. Neither the photographer
    # nor a reporter may decide it, even after withdrawing their own report.
    return not c.execute("""SELECT 1 FROM media_changes WHERE asset=? AND owner=?
                            AND (operation='submit' OR (operation='report' AND offer=?)) LIMIT 1""",
                         (row["asset"],user["name"],row["offer"])).fetchone()


def _view(c, user, row, *, detail=False):
    target = _target(c, row["offer"])
    mine = row["owner"] == user["name"]
    allowed = _can_review(c, user, row, target)
    if not mine and not allowed:
        raise Problem(404, "unknown_request")
    info = {k:row[k] for k in ("id","offer","operation","base","revision","reason","at",
                                "state","reviewed","explanation","withdrawn","withdrawal")}
    info.update({k:target[k] for k in ("placeId","windowId","campus","kind","place","stall","name","spec")})
    info.update(mine=mine, canReview=allowed and row["state"]=="pending",
                media_version=media.version(c), author="")
    if row["operation"]=="submit":
        asset = c.execute("""SELECT a.author,a.kind,a.license,a.sha256,b.width,b.height
            FROM media_assets a JOIN media_blobs b USING(sha256) WHERE a.asset=?""",(row["asset"],)).fetchone()
        if asset and media.valid_grant_time(row["captured"], row["at"], row["expires"]):
            info.update(author=asset["author"], photo=dict(asset, capturedAt=row["captured"], validUntil=row["expires"]))
            if detail and row["state"]=="pending" and row["at"] <= policy.now() < row["expires"]:
                def encoded(sha):
                    data = c.execute("SELECT payload FROM media_blobs WHERE sha256=?", (sha,)).fetchone()[0]
                    return base64.b64encode(data).decode()
                info["photo"].update(jpeg=encoded(asset["sha256"]), variants=[
                    encoded(r[0]) for r in c.execute("SELECT sha256 FROM media_variants WHERE asset=?", (row["asset"],))])
    elif detail:
        picture = media.lookup(c, row["offer"])
        info["currentMedia"] = picture if picture and picture["asset"] == row["asset"] else None
    return info


def _submit(c, user, body):
    report = body.get("operation") == "report"
    keys = {"id","operation","offer","base","revision","reason"}
    require(set(body)==(keys if report else keys | {"photo"}) and body["operation"] in ("submit","report"))
    key, offer = store.identifier(body["id"]), store.identifier(body["offer"])
    reason = store.field(body["reason"],160)
    digest = hashlib.sha256(store.dump(body).encode()).digest()
    old = c.execute("SELECT * FROM media_changes WHERE id=?", (key,)).fetchone()
    if old:
        if old["owner"] != user["name"] or old["digest"] != digest:
            raise Problem(409, "request_id_reused")
        return _view(c,user,old)
    target = _target(c,offer)
    _check(c,target,body["base"],body["revision"])
    now = policy.now()
    if c.execute("SELECT count(*) FROM media_changes WHERE owner=? AND at>?",
                 (user["name"],now-60)).fetchone()[0] >= 10:
        raise Problem(429,"try_later",retryAfter=60)
    if report:
        photo = media.lookup(c,offer)
        if not photo:
            raise Problem(404,"image_unavailable")
        asset, taken, end = photo["asset"], None, None
    else:
        asset, taken, end = _upload(c,key,body["photo"],now)
    c.execute("""INSERT INTO media_changes
        (id,owner,offer,base,revision,operation,digest,reason,at,asset,captured,expires,state)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'pending')""", (key,user["name"],offer,body["base"],
        body["revision"],body["operation"],digest,reason,now,asset,taken,end))
    return _view(c,user,c.execute("SELECT * FROM media_changes WHERE id=?",(key,)).fetchone())


def _review(c,user,row,body):
    target = _target(c,row["offer"])
    if not _can_review(c,user,row,target):
        raise Problem(403,"forbidden")
    require(set(body)=={"ok","reason"} and type(body["ok"]) is bool)
    reason = store.field(body["reason"],160)
    result = "approved" if body["ok"] else "rejected"
    if row["state"]!="pending":
        if row["reviewer"]==user["name"] and row["state"]==result and row["explanation"]==reason:
            return
        raise Problem(409,"already_reviewed")
    now = policy.now()
    if body["ok"]:
        _check(c,target,row["base"],row["revision"])
        if row["operation"]=="submit":
            if not media.valid_grant_time(row["captured"], row["at"], row["expires"]) or now < row["at"]:
                raise Problem(409,"invalid_grant_time")
            if now >= row["expires"]:
                raise Problem(409,"license_expired")
    c.execute("""UPDATE media_changes SET state=?,reviewer=?,reviewed=?,explanation=? WHERE id=?""",
              (result,user["name"],now,reason,row["id"]))
    if not body["ok"]:
        if row["operation"]=="submit":
            _discard(c,row["asset"])
        return
    if row["operation"]=="submit":
        c.execute("""UPDATE media_assets SET status='approved',reviewed_by=?,reviewed_at=?
                     WHERE asset=? AND status='quarantine'""", (user["name"],now,row["asset"]))
        asset = row["asset"]
    else:
        if media.inventory(c,row["offer"])["asset"] != row["asset"]:
            raise Problem(409,"changed")
        asset = None
    media.change(c,user["name"],row["offer"],asset,row["base"],reason)


def _withdraw(c,user,row,body):
    if user["name"] != row["owner"]:
        raise Problem(403,"forbidden")
    require(set(body)=={"reason"})
    reason = store.field(body["reason"],160)
    if row["state"]=="withdrawn" and row["withdrawal"]==reason:
        return
    if row["state"]=="pending":
        if row["operation"]=="submit":
            _discard(c,row["asset"])
    elif row["state"]=="approved" and row["operation"]=="submit":
        # The author revokes their grant even if a later photo has replaced it.
        # Do not remove the replacement and do not allow rollback to this asset.
        media._release(c,user["name"],row["offer"],row["asset"],None,"withdraw_grant",
                       media.version(c),reason,False)
        c.execute("UPDATE media_assets SET status='revoked' WHERE asset=?", (row["asset"],))
    else:
        raise Problem(409,"already_reviewed")
    c.execute("""UPDATE media_changes SET state='withdrawn',withdrawn=?,withdrawal=? WHERE id=?""",
              (policy.now(),reason,row["id"]))


def handle(c,user,method,path,body,query):
    if path == "/v2/media-missing" and method == "GET":
        params = public_api.params(query)
        require(set(params)=={"campus"})
        campus = params["campus"]
        policy._authorize(c, user["name"], campus)
        items = []
        for row in c.execute(TARGET+" WHERE p.campus=? AND r.offer_id IS NULL ORDER BY p.id,w.id,o.id",(campus,)):
            if not media.lookup(c, row["id"]):
                target = dict(row)
                del target["retired"]
                if not target["stall"] or store.AMBIGUOUS.search(target["stall"]):
                    target["windowId"] = None
                items.append(target)
        return dict(items=items,media_version=media.version(c))
    require(not query, "bad_query")
    if path == BASE and method=="POST":
        return _submit(c,user,body)
    if path == BASE and method=="GET":
        items = []
        for row in c.execute("""SELECT m.* FROM media_changes m JOIN menu_offers o ON o.id=m.offer
                JOIN menu_windows w ON w.id=o.window_id JOIN menu_places p ON p.id=w.place_id
                WHERE m.owner=? OR (?='maintainer' AND p.campus IN (SELECT campus FROM menu_scopes
                WHERE owner=?)) ORDER BY m.rowid DESC LIMIT 200""",(user["name"],user["role"],user["name"])):
            if row["owner"]==user["name"] or _can_review(c,user,row,_target(c,row["offer"])):
                items.append(_view(c,user,row))
        return dict(items=items,media_version=media.version(c))
    match = re.fullmatch(BASE+r"/([0-9a-f-]{36})(/review|/withdraw)?",path)
    if not match:
        raise Problem(404,"unknown_endpoint")
    key = store.identifier(match[1])
    row = c.execute("SELECT * FROM media_changes WHERE id=?", (key,)).fetchone()
    if not row:
        raise Problem(404,"unknown_request")
    if method=="POST" and match[2]=="/review":
        _review(c,user,row,body)
    elif method=="POST" and match[2]=="/withdraw":
        _withdraw(c,user,row,body)
    elif method=="GET" and not match[2]:
        return _view(c,user,row,detail=True)
    else:
        raise Problem(404,"unknown_endpoint")
    return _view(c,user,c.execute("SELECT * FROM media_changes WHERE id=?",(key,)).fetchone())

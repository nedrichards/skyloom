"""UAX #29 segmentation and validated UTF-8 facets."""

import html
import re
from urllib.parse import quote

import regex

from .domain import safe_url


def counts(text: str) -> tuple[int, int]:
    return len(regex.findall(r"\X", text)), len(text.encode("utf-8"))


def validate(text, attachments=(), video=None):
    graphemes, size = counts(text)
    if graphemes > 300 or size > 3000:
        return "Posts allow 300 characters and 3000 UTF-8 bytes."
    if not text.strip() and not attachments and video is None:
        return "Write something or add media."
    if video is not None and attachments:
        return "Attach images or one video to a post."
    if len(attachments) > 4:
        return "You can attach up to four images."
    if any(not a.alt.strip() for a in attachments):
        return "Add a description for each image."
    if video is not None:
        from .video_upload import validate_video

        return validate_video(video)
    return ""


def facet_url(features):
    """Use the first supported, usable feature on this UTF-8 span."""
    for feature in features:
        if not isinstance(feature, dict):
            continue
        kind = feature.get("$type")
        if kind == "app.bsky.richtext.facet#link":
            if url := safe_url(feature.get("uri")):
                return url
        elif kind == "app.bsky.richtext.facet#mention":
            did = feature.get("did")
            if isinstance(did, str) and did.startswith("did:"):
                return "https://bsky.app/profile/" + quote(did, safe=":")
        elif kind == "app.bsky.richtext.facet#tag":
            tag = feature.get("tag")
            if isinstance(tag, str) and tag and tag not in (".", ".."):
                return "https://bsky.app/hashtag/" + quote(tag, safe="")
    return ""


def markup(text, facets=()):
    if not facets:
        # Most rows have no facets: escaping needs neither a UTF-8 copy nor the
        # intermediate validation/sort/output containers used for byte offsets.
        return html.escape(text)
    raw = text.encode("utf-8")
    result, offset = [], 0
    valid = []
    for f in facets:
        if not isinstance(f, dict) or not isinstance(f.get("index"), dict):
            continue
        a, b = f["index"].get("byteStart"), f["index"].get("byteEnd")
        if type(a) is int and type(b) is int and isinstance(f.get("features"), (list, tuple)):
            valid.append(f)
    for facet in sorted(valid, key=lambda f: f["index"]["byteStart"]):
        start, end = facet["index"]["byteStart"], facet["index"]["byteEnd"]
        if not (offset <= start < end <= len(raw)):
            continue
        url = facet_url(facet["features"])
        if not url:
            continue
        try:
            # Decoding the span already checks both boundaries. The input is
            # valid UTF-8, so there is no need to decode the suffix each time.
            label = raw[start:end].decode("utf-8")
        except UnicodeDecodeError:
            continue
        result.append(html.escape(raw[offset:start].decode("utf-8")))
        result.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>')
        offset = end
    result.append(html.escape(raw[offset:].decode("utf-8")))
    return "".join(result)


async def facets_for(text, resolve):
    facets = []
    # Token boundaries avoid interpreting email addresses as mentions.
    pattern = r"https?://[^\s<>]+|(?<![\w@])@[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}|(?<!\w)#[\w]+"
    for match in re.finditer(pattern, text):
        token = match.group().rstrip(".,;:!?)]}")
        if token.startswith("http"):
            if not safe_url(token):
                continue
            feature = {"$type": "app.bsky.richtext.facet#link", "uri": token}
        elif token.startswith("@"):
            did = await resolve(token[1:])
            if not did:
                continue
            feature = {"$type": "app.bsky.richtext.facet#mention", "did": did}
        else:
            if counts(token[1:])[0] > 64:
                continue
            feature = {"$type": "app.bsky.richtext.facet#tag", "tag": token[1:]}
        start = len(text[: match.start()].encode("utf-8"))
        facets.append(
            {
                "$type": "app.bsky.richtext.facet",
                "index": {"byteStart": start, "byteEnd": start + len(token.encode("utf-8"))},
                "features": [feature],
            }
        )
    return facets

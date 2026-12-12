"""Immutable view data and defensive lexicon mapping; no GTK or network imports."""

import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from urllib.parse import quote, urlparse

from .feed_state import Bookmark, FeedGap, post_address


@dataclass(frozen=True, slots=True)
class Author:
    did: str
    handle: str
    name: str
    avatar: str = ""
    bio: str = ""
    followers: int | None = None
    following_count: int | None = None
    posts_count: int | None = None
    following: str = ""
    muted: bool = False
    blocking: str = ""
    labels: tuple[str, ...] = ()
    banner: str = ""
    avatar_local: bool = False
    banner_local: bool = False
    blocked_by: bool = False
    blocking_by_list: bool = False
    muted_by_list: bool = False

    @property
    def block_active(self) -> bool:
        return bool(self.blocking or self.blocked_by or self.blocking_by_list)

    @property
    def mute_active(self) -> bool:
        return self.muted or self.muted_by_list


@dataclass(frozen=True, slots=True)
class Media:
    url: str
    alt: str
    fullsize: str = ""
    local: bool = False
    width: int = 0
    height: int = 0


@dataclass(frozen=True, slots=True)
class Video:
    playlist: str
    alt: str = ""
    thumbnail: str = ""
    width: int = 0
    height: int = 0
    local: bool = False


@dataclass(frozen=True, slots=True)
class Post:
    uri: str
    cid: str
    author: Author
    text: str
    created: str
    likes: int = 0
    reposts: int = 0
    replies: int = 0
    like_uri: str = ""
    repost_uri: str = ""
    facets: tuple[dict, ...] = ()
    images: tuple[Media, ...] = ()
    quote: Post | None = None
    external: tuple[str, str, str] | None = None
    labels: tuple[str, ...] = ()
    context: str = ""
    root: tuple[str, str] | None = None
    unavailable: str = ""
    parent: tuple[str, str] | None = None
    bookmarked: bool = False
    reply_disabled: bool = False
    embedding_disabled: bool = False
    video: Video | None = None
    unsupported_attachment: bool = False
    external_thumb: str = ""

    @property
    def link(self):
        return f"https://bsky.app/profile/{quote(self.author.did, safe=':')}/post/{quote(self.uri.rsplit('/', 1)[-1])}"


@dataclass(frozen=True, slots=True)
class Page:
    posts: tuple[Post, ...]
    cursor: str | None = None
    cached: bool = False


@dataclass(frozen=True, slots=True)
class Notice:
    author: Author
    reason: str
    uri: str
    subject: str
    read: bool
    indexed_at: str

    @property
    def post_uri(self):
        if self.reason in ("reply", "mention", "quote", "subscribed-post"):
            uri = self.uri
        elif self.reason in ("like", "repost", "like-via-repost", "repost-via-repost"):
            uri = self.subject
        else:
            return ""
        # Feed likes and other non-post events cannot be opened as threads.
        return uri if post_address(uri) else ""


def unique_posts(posts, known=()):
    """Keep the first occurrence of each incoming URI in server order."""
    seen = set(known)
    result = []
    for post in posts:
        if post.uri not in seen:
            seen.add(post.uri)
            result.append(post)
    return result


def retained_metadata(posts, values):
    keys = {post.uri for post in posts}
    return {key: value for key, value in values.items() if key in keys}


# Keep a live reading window below GTK's 200-row tracker budget, including gaps
# and the footer. Larger archived histories remain available through real cursors.
POST_WINDOW = 150


@dataclass
class Pager:
    """Bounded window, de-duplication and repeated-cursor protection."""

    posts: list[Post] = field(default_factory=list)
    cursor: str | None = None
    seen_cursors: set[str] = field(default_factory=set)
    page_starts: dict[str, str | None] = field(default_factory=dict)
    gaps: dict[str, str | None] = field(default_factory=dict)

    def bounded(self, anchor=None):
        """Normalise an older saved window without skipping its real continuation."""
        if len(self.posts) <= POST_WINDOW:
            return self
        anchor_index = next((i for i, p in enumerate(self.posts) if p.uri == anchor), 0)
        start = min(max(0, len(self.posts) - POST_WINDOW), max(0, anchor_index - 30))
        end = start + POST_WINDOW
        cursor = self.cursor
        if end < len(self.posts):
            boundaries = [
                (i, self.page_starts[p.uri])
                for i, p in enumerate(self.posts[: end + 1])
                if self.page_starts.get(p.uri)
            ]
            if boundaries:
                boundary, cursor = boundaries[-1]
                # A page boundary after the anchor can be the exact new tail.
                # Otherwise replay that real page and de-duplicate retained records.
                if boundary > max(start, anchor_index):
                    end = boundary
            else:
                # Preserve readable legacy data until a real page boundary is
                # available; never skip history or invent a continuation cursor.
                return self
        posts = self.posts[start:end]
        return Pager(
            posts,
            cursor,
            set(self.seen_cursors) if cursor == self.cursor else set(),
            retained_metadata(posts, self.page_starts),
            retained_metadata(posts, self.gaps),
        )

    def projected(self, states=None):
        states = states or {}
        result = []
        for post in self.posts:
            if post.uri in self.gaps:
                result.append(states.get(post.uri, FeedGap(post.uri, self.gaps[post.uri])))
            result.append(post)
        return result

    def reconciled(self, page, *, reorder=False, anchor=None):
        """Retain omissions as history; absence from a head page is not deletion."""
        head = unique_posts(page.posts)[:POST_WINDOW]
        if not self.posts:
            result = Pager()
            result.merge(Page(tuple(head), page.cursor), reset=True)
            return result
        known = {p.uri for p in self.posts}
        incoming = {p.uri: p for p in head}
        combined = (
            head + [p for p in self.posts if p.uri not in incoming]
            if reorder
            else [p for p in head if p.uri not in known]
            + [incoming.get(p.uri, p) for p in self.posts]
        )
        starts = self.page_starts.copy()
        if head:
            starts[head[0].uri] = None
        gaps = self.gaps.copy()
        if head and not known.intersection(incoming):
            gaps[self.posts[0].uri] = page.cursor
        # The cursor always belongs to the retained tail, never to a prepended head.
        cursor = self.cursor
        if len(combined) > POST_WINDOW:
            anchor_index = next((i for i, p in enumerate(combined) if p.uri == anchor), 0)
            boundaries = [
                (i, starts[p.uri])
                for i, p in enumerate(combined[: POST_WINDOW + 1])
                if starts.get(p.uri)
            ]
            if anchor_index < POST_WINDOW and boundaries:
                end, cursor = boundaries[-1]
                # Retain a partial page when necessary; re-fetch from its real boundary.
                end = max(end, anchor_index + 1)
                combined = combined[:end]
            else:
                prefix = combined[: min(30, max(0, len(combined) - (POST_WINDOW - 30)))]
                start = max(
                    len(prefix), min(anchor_index, len(combined) - (POST_WINDOW - len(prefix)))
                )
                end = start + POST_WINDOW - len(prefix)
                suffix = combined[start:end]
                if end < len(combined):
                    cursor = next(
                        (starts[p.uri] for p in reversed(combined[: end + 1]) if starts.get(p.uri)),
                        page.cursor,
                    )
                if suffix and prefix:
                    gaps[suffix[0].uri] = page.cursor
                combined = prefix + suffix
        return Pager(
            combined,
            cursor,
            set(self.seen_cursors) if cursor == self.cursor else set(),
            retained_metadata(combined, starts),
            retained_metadata(combined, gaps),
        )

    def appended(self, page, *, anchor=None):
        added = unique_posts(page.posts, (p.uri for p in self.posts))
        combined = self.posts + added
        anchor_index = next((i for i, p in enumerate(combined) if p.uri == anchor), len(combined))
        start = min(max(0, len(combined) - POST_WINDOW), anchor_index)
        end = start + POST_WINDOW
        retained = combined[start:end]
        starts = self.page_starts.copy()
        if added:
            starts[added[0].uri] = self.cursor
        cursor = self.cursor if end < len(combined) else page.cursor
        # A partial retained page must be fetched again from its actual request cursor.
        seen = set(self.seen_cursors)
        if end < len(combined):
            seen.discard(cursor)
        elif cursor in seen:
            cursor = None
        elif cursor:
            seen.add(cursor)
        return Pager(
            retained,
            cursor,
            seen,
            retained_metadata(retained, starts),
            retained_metadata(retained, self.gaps),
        )

    def bridge(self, before, page, *, anchor=None):
        """Fill one known gap, stopping at a verified overlap or an exhausted cursor."""
        if before not in self.gaps:
            return self
        index = next(i for i, p in enumerate(self.posts) if p.uri == before)
        prefix, suffix = self.posts[:index], self.posts[index:]
        suffix_keys = {p.uri for p in suffix}
        prefix_keys = {p.uri for p in prefix}
        overlap = any(p.uri in suffix_keys for p in page.posts)
        added = unique_posts(page.posts, prefix_keys | suffix_keys)
        gaps = self.gaps.copy()
        if overlap:
            gaps.pop(before)
        else:
            gaps[before] = page.cursor
        starts = self.page_starts.copy()
        if added:
            starts[added[0].uri] = self.gaps[before]
        combined = prefix + added + suffix
        cursor = self.cursor
        seen = set(self.seen_cursors)
        if len(combined) > POST_WINDOW:
            anchor_index = next((i for i, p in enumerate(combined) if p.uri == anchor), 0)
            if anchor_index >= POST_WINDOW:
                return self
            # Keep the reader and the newly connected segment. Rewind the omitted
            # tail to a real cursor; pages already archived can be replayed offline.
            cursor = next(
                (starts[p.uri] for p in reversed(combined[: POST_WINDOW + 1]) if starts.get(p.uri)),
                self.gaps[before],
            )
            seen.clear()
            combined = combined[:POST_WINDOW]
        return Pager(
            combined,
            cursor,
            seen,
            retained_metadata(combined, starts),
            retained_metadata(combined, gaps),
        )

    def merge(self, page: Page, reset=False):
        start = None if reset else self.cursor
        if reset:
            self.posts.clear()
            self.seen_cursors.clear()
            self.page_starts.clear()
            self.gaps.clear()
        added = unique_posts(page.posts, (p.uri for p in self.posts))
        if added:
            self.page_starts[added[0].uri] = start
        self.posts.extend(added)
        self.posts = self.posts[-POST_WINDOW:]
        self.page_starts = retained_metadata(self.posts, self.page_starts)
        self.gaps = retained_metadata(self.posts, self.gaps)
        self.cursor = page.cursor if page.cursor not in self.seen_cursors else None
        if page.cursor:
            self.seen_cursors.add(page.cursor)


@dataclass(frozen=True, slots=True)
class CachedFeed:
    pager: Pager
    bookmark: Bookmark | None = None


def deleted_post(post):
    """Retain identity and thread edges, never the deleted record's content."""
    return replace(
        post,
        text="",
        facets=(),
        images=(),
        quote=None,
        external=None,
        external_thumb="",
        video=None,
        unsupported_attachment=False,
        labels=(),
        likes=0,
        reposts=0,
        replies=0,
        like_uri="",
        repost_uri="",
        unavailable="This post was deleted.",
        reply_disabled=True,
        embedding_disabled=True,
    )


def reconcile_deleted(post, deleted):
    if not isinstance(post, Post):
        return post
    if post.uri in deleted:
        return deleted_post(post)
    if post.quote:
        quote = reconcile_deleted(post.quote, deleted)
        if quote != post.quote:
            return replace(post, quote=quote)
    return post


def find_post(posts, uri):
    """Find a retained post or quoted record without revisiting quote cycles."""
    visited = set()
    for post in posts:
        while isinstance(post, Post) and post.uri not in visited:
            if post.uri == uri:
                return post
            visited.add(post.uri)
            post = post.quote
    return None


_UNSAFE_URL = re.compile(r"[\s\\\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def safe_url(value: str) -> str:
    # Reject ambiguous input before parsing. urlparse silently strips some
    # controls, but we pass the original string to the browser or HTTP client.
    if not isinstance(value, str) or not value or _UNSAFE_URL.search(value):
        return ""
    try:
        u = urlparse(value)
        if (
            u.scheme not in ("https", "http")
            or not u.hostname
            or u.username is not None
            or "%" in u.netloc
            or u.netloc.endswith(":")
            or u.port == 0  # Access also validates syntax and range.
        ):
            return ""
    except ValueError:
        return ""
    return value


def safe_https_url(value: str) -> str:
    value = safe_url(value)
    return value if value.startswith("https://") else ""


def author_from(d: dict) -> Author:
    viewer = d.get("viewer") or {}
    blocking = viewer.get("blocking") or ""
    blocking_by_list = viewer.get("blockingByList") is not None
    # AppView can return a list URI in the blocking field.
    if blocking and blocking.split("/")[3:4] != ["app.bsky.graph.block"]:
        blocking_by_list = True
        blocking = ""
    muted_by_list = viewer.get("mutedByList") is not None
    return Author(
        did=d.get("did", ""),
        handle=d.get("handle", "Unknown account"),
        name=d.get("displayName") or d.get("display_name") or d.get("handle", "Unknown account"),
        avatar=safe_url(d.get("avatar", "")),
        bio=d.get("description", d.get("bio", "")),
        followers=d.get("followersCount"),
        following_count=d.get("followsCount"),
        posts_count=d.get("postsCount"),
        following=viewer.get("following", ""),
        # AppView's full mute flag includes list mutes.
        muted=bool(viewer.get("muted")) and not muted_by_list,
        blocking=blocking,
        labels=tuple(x.get("val", "labelled") for x in d.get("labels", [])),
        banner=safe_url(d.get("banner", "")),
        blocked_by=bool(viewer.get("blockedBy")),
        blocking_by_list=blocking_by_list,
        muted_by_list=muted_by_list,
    )


QUOTE_MESSAGES = {
    "app.bsky.embed.record#viewBlocked": "Quoted post unavailable because of a block.",
    "app.bsky.embed.record#viewDetached": "The author detached this quote.",
    "app.bsky.embed.record#viewNotFound": "The quoted post could not be found.",
}


def post_from(d: dict, depth=0) -> Post:
    rec = d.get("record") or {}
    viewer = d.get("viewer") or {}
    embed = d.get("embed") or {}
    images, quoted, external, unavailable, video = [], None, None, "", None
    kind = embed.get("$type", "")
    media = embed.get("media", embed)
    gallery = media.get("$type") == "app.bsky.embed.gallery#view"
    image_views = (media.get("items") if gallery else media.get("images")) or ()
    limit = 20 if gallery else 4
    unsupported = (
        bool(rec.get("embed") and not embed)
        or len(d.get("embeds") or ()) > 1
        or len(image_views) > limit
    )
    for im in image_views[:limit]:
        if not isinstance(im, dict) or (
            gallery and im.get("$type") != "app.bsky.embed.gallery#viewImage"
        ):
            unsupported = True
            continue
        thumb = safe_url(im.get("thumbnail" if gallery else "thumb") or "")
        fullsize = safe_url(im.get("fullsize") or "")
        if gallery and not (thumb or fullsize):
            unsupported = True
            continue
        ratio = im.get("aspectRatio")
        ratio = ratio if isinstance(ratio, dict) else {}
        width, height = ratio.get("width", 0), ratio.get("height", 0)
        valid = all(type(n) is int and 0 < n <= 100000 for n in (width, height))
        images.append(
            Media(
                thumb or fullsize,
                im.get("alt") or "",
                fullsize,
                width=width if valid else 0,
                height=height if valid else 0,
            )
        )
    external_thumb = ""
    labels = tuple(x.get("val", "labelled") for x in d.get("labels", []))
    if isinstance(e := media.get("external"), dict):
        uri = safe_url(e.get("uri"))
        external = (uri, e.get("title") or "Link", e.get("description") or "")
        external_thumb = safe_https_url(e.get("thumb")) if uri else ""
        labels += tuple(x.get("val", "labelled") for x in e.get("labels") or ())
        unsupported |= not uri
    if "video" in kind or "video" in media.get("$type", ""):
        playlist = safe_https_url(media.get("playlist", ""))
        if playlist:
            ratio = media.get("aspectRatio") or {}
            width, height = ratio.get("width", 0), ratio.get("height", 0)
            video = Video(
                playlist,
                media.get("alt", ""),
                safe_https_url(media.get("thumbnail", "")),
                width if isinstance(width, int) and 0 < width <= 100000 else 0,
                height if isinstance(height, int) and 0 < height <= 100000 else 0,
            )
        else:
            unavailable = "This video is unavailable."
            unsupported = True
    elif media and ("media" in embed or "record" not in embed) and not (images or external):
        unsupported = True
    if "record" in embed:
        q = embed["record"]
        if "record" in q:
            q = q["record"]
        if reason := QUOTE_MESSAGES.get(str(q.get("$type"))):
            unavailable = f"{unavailable} {reason}".strip()
        elif depth < 2 and "author" in q and "value" in q:
            # ViewRecord carries the hydrated view of the post's embed in an array.
            embeds = q.get("embeds") or ()
            quoted = post_from(
                {**q, "record": q["value"], "embed": embeds[0] if embeds else q.get("embed")},
                depth + 1,
            )
        else:
            unsupported = True
    reply = rec.get("reply") or {}
    root = reply.get("root")
    return Post(
        uri=d.get("uri", ""),
        cid=d.get("cid", ""),
        author=author_from(d.get("author") or {}),
        text=rec.get("text", ""),
        created=rec.get("createdAt", d.get("indexedAt", "")),
        likes=d.get("likeCount", 0),
        reposts=d.get("repostCount", 0),
        replies=d.get("replyCount", 0),
        like_uri=viewer.get("like", ""),
        repost_uri=viewer.get("repost", ""),
        bookmarked=viewer.get("bookmarked", False),
        reply_disabled=viewer.get("replyDisabled", False),
        embedding_disabled=viewer.get("embeddingDisabled", False),
        facets=tuple(rec.get("facets") or []),
        images=tuple(images),
        quote=quoted,
        external=external,
        external_thumb=external_thumb,
        video=video,
        unsupported_attachment=unsupported,
        labels=labels,
        root=(root["uri"], root["cid"]) if root else None,
        unavailable=unavailable,
        parent=(reply["parent"]["uri"], reply["parent"]["cid"]) if reply.get("parent") else None,
    )


def feed_from(d: dict) -> Page:
    posts = []
    for item in d.get("feed", []):
        if "post" not in item:
            continue
        p = post_from(item["post"])
        reason = item.get("reason") or {}
        if "by" in reason:
            p = replace(p, context=f"Reposted by {author_from(reason['by']).name}")
        elif item.get("reply") or p.parent or p.root:
            p = replace(p, context="In a conversation")
        posts.append(p)
    return Page(tuple(posts), d.get("cursor"))


def local_timestamp(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone().strftime("%d %b %Y, %H:%M %Z") if dt.tzinfo else ""
    except ValueError, TypeError, OverflowError, OSError:
        return ""


def relative_time(value: str, now=None) -> str:
    try:
        dt = datetime.fromisoformat(value)
        now = now or datetime.now(UTC)
        seconds = max(0, int((now - dt).total_seconds()))
        if seconds < 60:
            return "Just now"
        if seconds < 3600:
            return f"{seconds // 60} min"
        if seconds < 86400:
            return f"{seconds // 3600} h"
        local = dt.astimezone()
        return local.strftime("%d %b" if local.year == now.astimezone().year else "%d %b %Y")
    except ValueError, TypeError, OverflowError, OSError:
        return ""

# Changelog

## Unreleased

- Filter notifications by All, Read or Unread. Show Unread below the time
  and check positive sidebar counts against the newest notifications.
- Fix an automatic refresh error when opening Notifications. Exit quietly
  with status 130 when interrupted from a terminal with Ctrl+C.
- Open replies, mentions and quotes directly from Notifications. Show the
  handle, activity and time, and use the same destination for keyboard actions.
- Show the destination host and an optional thumbnail on link cards. Open
  Link details to read the full description or copy the address.
- Recognise supported rich-text features after unknown ones. Explain blocked,
  detached and missing quotes separately and retain the enclosing post's actions.
- Apply mutes and blocks to retained posts and quotes, skip muted and blocked
  account imagery, and respect hidden content and interaction limits in shortcuts.
- Reject malformed browser links and custom server addresses. Reuse cookie-free
  image connections, limit transfer time and reduce repeated texture accounting.
- Fetch all posts for a saved reading window in one database query. Keep the
  full post when a partial quote arrives on the same or a later page.
- Show photo galleries in posts and quotes, with four previews and access to every photo in the image viewer.
- Explain when an attachment cannot be displayed and offer to open its post in Bluesky.

- Show photos and other supported attachments returned inside quoted posts, including after revealing labelled content.

- Hide the insertion caret in post cards while keeping text selection and copying.

- Open the composer when selecting New post from the main menu.

- Put the full GPL-3.0-or-later text in the root `LICENSE` file so GitHub can
  identify the repository licence; retain scope and attribution details in
  `docs/LICENSING.md`.
- Preserve unread drafts when restoration fails or the composer closes during
  loading. Replacing a prepared image also preserves the previous copy if the
  new write fails.
- Keep confirmed bookmark removals and post deletions visible across stale
  server reads and local cache failures.
- Recognise the PDS's missing-record response when opening profile and thread
  controls or removing a record.
- Keep sign-in and write requests on their original HTTPS origin through redirects.
- Hide posts covered by list mutes, list blocks or a block by the author. Hiding
  a labelled parent also dismisses its open preview on Home.

- Retry incomplete sign-out cleanup and keep local writes blocked while it is
  pending. Remove the saved session once local cleanup succeeds.
- Retain confirmed notification seen state when showing a staged update.
- Show a retry in the current viewport when fetching the newest posts fails.
- Show the video publishing phase and keep the draft when cancelling before
  post creation begins.
- Limit automatic viewport media admission so foreground actions can run and
  resume deferred previews when capacity opens.
- Cache up to four recently visited native feed views when system memory allows.
  Release hidden views under memory pressure and restore their saved reading
  positions on return. Skip idle feed and row work during construction and
  scrolling.

- Double-click or double-tap the selected feed tab to jump to the newest posts.

- Show multi-image posts in a compact grid and open the viewer at the selected image.
- Activate links, mentions and hashtags directly from selectable post text.

- Keep the loading screen in place while a saved feed position settles,
  then crossfade to that position before revealing the feed selector.

- Preserve focus when switching between Show content and Hide labelled content
  in a window that has no global input focus.

- Add zoom, fit and pan to the image viewer, with independently scrollable
  descriptions beside portrait images on wide dialogs and below other images.
- Browse a post’s images in the viewer with Previous, Next and a position
  indicator, starting at the selected thumbnail.

- Count viewport media bounds calls in the local layout trace.

- Keep scoped request failures tied to the newest submission under worker load,
  and report when a publish attempt stopped before the current draft was saved.
- Index encoded image size and recency after the initial disk scan so steady-state
  writes can enforce the same limits without rescanning the directory.
- Prototype a reading marker after jumping to new posts, a preview from the Home
  conversation pill when the parent is in the feed, and explicit inline video
  resume within the current session.

- Refresh relative post timestamps once per minute with a shared suspend-aware
  timer, on window activation and when cards become visible; change only labels
  whose displayed text differs.

- Add a default-off “Always show alt text” reading preference for feed image
  descriptions; image overlays retain descriptions and Copy description.

- Update dnspython to 2.9.2 for GHSA-vvf4-9x63-8xvv, keeping runtime,
  development and hashed locks and the two-architecture wheel manifest aligned.

- Handle separate container checkouts with exact per-command Git ownership
  trust, qualify release asset paths for ShellCheck and refresh legacy display
  helper build configuration for ARM64.

- Add native x86_64 and aarch64 CI with installed Flatpak tests, downloadable
  preview bundles, failure diagnostics and demo screenshot contact sheets, using
  the official Flathub build container and Flatpak Builder action.
- Check dependency-lock and wheel parity, report runtime and PyPI dependency
  health, and schedule SDK, generated-boundary and Wayland compatibility checks
  on both architectures.
- Replace the ARM64-only release builder with verified dual-architecture builds,
  checksums, signed artifact provenance and optional draft release preparation.
  Publication remains manual.

## 0.1.2 — 14 November 2026

- Load video thumbnails from Bluesky’s video service and follow checked redirects to its video CDN, keeping existing cache, download-policy and image-size limits.

- Keep active reading windows below GTK’s row-tracker capacity to stop mixed-height feeds repeatedly rebuilding rows during long scrolling. Preserve differently sized media, archived history, reading anchors and real pagination cursors when opening older saved windows.

- Avoid feed relayout when image/video thumbnail pixels arrive or are evicted, and create inline video controls only on Play. Keep aspect-aware previews, centred cropping, descriptions and playback.

- Show video thumbnails in feed rows and play videos inline on request, with native sound/seek controls, explicit retry and single-player lifecycle cleanup.

- Add light/dark showcase screenshots and the 0.1.1 release link to AppStream metadata.

- Give feed images aspect-aware previews up to 560 pixels tall, using supplied dimensions without pixel analysis. Preserve reserved geometry through loading, failures and eviction.

- Keep the feed-management browser action available while the main menu has focus or is closing.

- Prefer current saved-feed preferences over legacy entries, preventing removed feeds reappearing; preserve pinned custom-feed order. Add a main-menu link to Bluesky’s saved-feed editor.

- Preserve confirmed profile, follow, mute/block and reaction changes across briefly stale service reads. Keep new posts, replies and quotes visible while indexing catches up, and refresh the active profile or thread after publishing.
- Query unread notifications with the confirmed seen cutoff, retaining read markers without hiding newer arrivals. Report draft cleanup failures separately from a successful publish.

- Place your profile actions and other people’s profile actions beside the identity when they fit, show newly uploaded banners immediately after saving, and integrate the banner above the identity with an overlapping profile picture.

## 0.1.1 — 13 November 2026

- Update atproto to 0.0.74 with verified wheel hashes. Use typed page-item access for feeds, search, people, bookmarks and notifications, and share the SDK's public serializer to preserve unknown records and extension fields.

- Save and remove private server bookmarks, including unavailable posts, and browse them in a native paged list.

- Control reply and quote permissions, hide and restore replies, and detach and reattach quotes with ownership and record-version checks.

- Play videos with native controls and sound, without feed autoplay. Prepare and upload described MP4 clips, retaining drafts on failure and stripping metadata from private copies.

- Edit your display name, description, profile picture and banner with conflict checks and preserved profile metadata. Browse paged followers and following from profile counts.

- Delete your own posts with confirmation, ownership and record-version checks. Keep deleted placeholders across feeds, conversations, quoted posts and account-local caches, including stale responses.

- Share native test fixtures, make Meson reject skipped coverage, reject missing displays before native setup and report undelivered X11 input before keyboard assertions.

- Keep two fresh showcase screenshots and generate other captures locally; remove icon preview artefacts and the historical model benchmark, and shorten the README.

- Reduce contributor documentation to practical guides and unresolved work; remove completed reviews, duplicated test descriptions and historical benchmark output.

- Keep a single tap on the active Home destination still throughout the focus handoff. Select a visible row and transfer logical list focus without scrolling it into view and snapping back; keep double-tap refresh and position Undo.

- Make every explicit feed-top action request the newest page, including Home double-click/double-tap and Ctrl+Home when an older head page is still loaded. Keep the same refresh, error recovery and position Undo path for arrival notifications.

- Give startup loading its own content page so the feed loading footer and separator cannot show through. Use one loading message, the existing full-colour Skyloom icon and a native spinner, then reveal feed content before the header transition.

- Make Go to top fetch the newest feed page when paging has evicted it from the reading window, including when the viewport is already at a leading gap. Explicit refresh supersedes pending gap/tail requests; leading gaps remain manually loadable without automatic request cascades.

- Show a native loading state beneath the Skyloom title at startup. Render the first cached/live feed or recovery state before fading the title into the feed selector. Settle the selector’s first responsive layout without another fade. Load pinned feeds and notification counts after the main feed; identify supporting-request failures and offer Retry.

- Offer refresh Undo only for a real jump from a restorable reading position, labelled “Moved to top”. Keep refresh-at-top and repeated top actions from replacing existing Undo, reject missing restore targets, and ignore conversation return actions whose target is already visible or absent. Refreshed data remains loaded after position Undo.

- Prioritise full feed names and selector controls in the Home header. Show New post, then Refresh, only when measured spare space includes an extra button-width allowance; keep both actions in the menu and keyboard shortcuts.

- Give nonempty feeds quiet “End of feed” text when pagination has completed without a continuation cursor. Keep loading, retry, paused paging and empty-feed states distinct.

- Say “New posts available” in feed arrival notifications instead of showing a partial count from fetched pages. Keep Go to top and reading-position Undo.

- Remove the manual feed-strip collapse/expand controls and their reserved width. Keep automatic expanded, scrollable and dropdown states.

- Apply shared momentum-aware, delta-based reading-anchor handling across Home/pinned feeds, profiles, Search and notifications. Avoid competing scroll corrections for appends and stable updates; preserve static anchors and focus when rows are removed. Keep conversation-specific loader handling independent.
- Reuse Search post cells and people/notification row/avatar shells, retain gap controls during busy/error changes, and keep reader anchors plus real continuation cursors when bounded profile/Search/notification windows fill. Add passive native touch activity tracking without claiming scrolling gestures.

- Keep Home feed selection inside the existing header: show a visible strip when space permits, scroll it horizontally as space tightens, and crossfade back to the dropdown at narrow widths. Preserve feed selection and reading state, with automatic adaptation and scroll controls. Remove superseded design experiments and captures.

- Animate narrow-window collapse on one 340 ms timeline: slide live content beneath a temporary in-memory render of the departing sidebar, avoiding the native sidebar spring finishing too quickly. Preserve reduced motion, resize reversals and native overlay controls.

- Enforce HTTPS on every SDK request, including redirects and session-discovered servers. Validate undo/unfollow/unblock record ownership, collection and subject before deletion, and use the verified CID to reject concurrent replacements. Preserve already-removed recovery and add adversarial SDK regressions.
- Serialize prepared attachment copies with account cleanup so late image work cannot recreate private files after sign-out. Ignore picker/preparation callbacks for a closed composer or retired account.

- Record the maintainer's improved scrolling retest and the remaining visual disturbance during new-item insertion in long conversations. Retain reviewed performance evidence and remove disposable local investigation outputs.

- Keep conversation loading from restoring an obsolete request-start position or issuing competing scroll commands during recent wheel/momentum input. Patch loader status in place, avoid reprojecting unchanged thread content, and use branch-aware automatic loading with a reading-progress-renewed, directional lookahead budget.

- Establish refresh-smoke screenshot geometry before saving reading anchors, preserving the original offset assertions across normal and large-text/high-contrast runs.

- Reduce list-width layout work with an eight-character body-width hint while preserving actual wrapping and native selection. Retain avatar/media widgets and content/action parent chains across cell bindings; build warning-only disclosure controls on demand. Scope action CSS locally and reduce unchanged model/context and plain-markup allocations. Add multilingual/large-text geometry and stale-avatar/media regressions, and preserve rejected scrolling comparisons in the performance report.

- Reuse native post headers, selectable body labels, reaction controls, menus, input controllers and quoted core cells across list bindings in feeds, profiles, search and conversations. Clear prior selection, popovers, delayed activation, label gates and media on recycling; guard late image callbacks with binding epochs.

- Start automatic paging two viewports ahead and hide healthy Load more controls; preserve explicit recovery and policy overrides. Keep image tiles at their reserved height after download failure and when automatic images are disabled. Add a scrolling architecture review with remaining row-construction and viewport-scan costs.

- Preserve the visible post and its pixel offset when Load posts in between enters its loading state, as well as on completion or retry.

- Harden thread prefetch after adversarial review: preserve response anchors and original freshness, fetch ancestry-only cache misses, retain local reactions across older responses, and target visible deep replies. Cancel speculative requests for foreground work, recover canceled controllers, and clear snapshots on sign-out.
- Avoid rewriting unchanged thread pills and restarting idle debounce on unrelated worker notifications; index cached subtree membership. Correct reading-position signal cleanup.

- Dismiss new-post arrival notices and clear their unseen count when the list reaches the top through any scrolling method.

- Remove the + suffix from position pills while retaining incomplete-context explanations. Add bounded visible-conversation prefetch on Home, share fresh snapshots with opened conversations, and load nearby conversation continuations ahead of reading.
- Jump directly to the top when moving more than a viewport, skipping intermediate scrolling and the top bounce while preserving reading-position Undo.

- Upgrade development Ruff to 0.17.3; enforce the reviewed shared-clock mock check and keep refresh-monitor test clocks local to their consumer.

- Suppress 1/1 and 1/1+ thread pills until at least two connected posts are known.

- Shorten position Undo toasts to two seconds and dismiss them when leaving the window, keeping keyboard Undo available. Use “Moved to top” for an explicit top jump, avoiding stale “Back at the top” feedback on resume. Reaction Undo retains its five-second timeout.

- Establish private GitHub source hosting for the client and thread-context/input improvements; retain documented human acceptance checks.

- Share thread position pills across feed, profile, search and quoted cards. Keep bounded relationship knowledge across views, update mounted pills in place and mark incomplete context with + without fetching threads in the background.
- Let a normal card-text click tolerate small pointer movements. Deliberate drags, double-click word selection, Shift-click selection, existing selections and links retain their native behaviour.

- Show a subtle position pill beside each conversation post's timestamp, such as 1/6. Count loaded posts in reading order, update as context arrives and mark incomplete conversations with +; expose the meaning to assistive technology.

- Slide the sidebar away when resizing into the narrow layout, using the native spring transition after the breakpoint handoff. Animate its return on widening, allow resize reversals and preserve native focus/menu behaviour. Skip the resize motion when reduced motion or disabled animations are requested.

- Announce each pending update batch once. Menus, page changes and window activity no longer replay an existing notice; repeated offers keep the current action without replacing its toast. Unchanged feed refreshes do not reannounce older pending posts, while genuinely distinct batches can still announce even with the same count.

- Prepare the source tree for sharing: strengthen local-file and credential exclusions, restrict screenshots to reviewed demo directories, document the repository audit and its Git-history limitation, clarify local installation and contribution expectations, and make GPLv3-or-later licensing explicit in package metadata and a project licence notice.

- Resolve the adversarial review: cancellation-safe account storage/secure persistence, atomic conversation row/index updates, owned Undo/request callbacks, unique gap records, interruptible header positioning and shared cursor/refresh state.
- Separate bookmark-only writes from post/window persistence, index URI lookups, preserve fresh payloads during legacy migration, remove retired state and bound decoded media/viewport ownership.
- Require native runtime/display coverage with no unexpected skips, add named GUI scenarios and matched performance comparison gates, and fix the Appearance popover's border/shadow seam without restyling unrelated popovers.

- Retain the original adversarial review and its reproduced defects alongside the implemented resolutions and regression evidence.

- Archive thousands of feed posts/pages locally with automatic age/count cleanup and protected reading windows. Persist per-feed post/offset/selection/neighbour positions, replay complete cached pages offline and guard account/lifecycle writes.
- Insert background arrivals immediately while preserving existing order and the reader's position. Accept refreshed ordering on restart or manual refresh, retain non-overlapping history behind explicit paged gaps, and make Go to top/Undo navigate without rolling back refreshed data.

- Use a normal plus button for New post in the header; reserve the suggested-action accent for Post inside the composer.

- Replace the full-width new-item banner with a page-scoped native toast (Go to top for feeds, Show for notifications) that leaves the viewport unchanged. Keep navigation after dismissal, with Show new items in the menu and Ctrl+Shift+Home. Add Brooklet-style, damped upper-edge feedback for wheel/no-op keyboard/top navigation; retain native smooth/touch overscroll and respect reduced motion, inactivity and power saver.

- Refine post cards with compact avatar/profile targets, natural-width wrapping label controls, quieter metadata and consistent symbolic action/count controls. Reserve the card cursor outline for direct keyboard focus; child controls retain their own rings and pointer selection has no full-card wash. Preserve profile focus through conversation content refresh and bundle original outline/filled symbolic hearts.

- Schedule automatic refresh with one suspend-aware deadline instead of a minute poll; resume from activity, focus and worker completion, and pause paging/queued media in inactive windows.
- Keep notification text and row geometry stable when read state changes; use a fixed envelope indicator and an accessible description. Add brief opacity feedback and accent styling for reactions and unread indicators, respecting both GTK motion settings, power saver, inactivity and recycling.

- Add a reproducible native frame/presentation, CPU, memory and allocation performance pass. Share decoded textures and concurrent image work, load uncached media near the viewport, build post menus lazily, recycle native row wrappers and index reaction updates. Marking notifications seen updates existing rows and preserves focus. Preserve native transitions, reduced motion, focus and cancellation/account boundaries. Detailed measurements and remaining frame-budget misses are in `docs/PERFORMANCE.md`.

- Make Show new posts and manual refresh preserve overlapping loaded history and its pagination cursor. Reuse unchanged tiles, patch reaction counts in place, jump to the newest post after layout settles, and reveal visible arrivals with a short opacity-only transition. Respect reduced motion and user input; Undo restores reading position while retaining local reactions.

- Keep profile actions and the post filter in one natural wrapping row. Move the signed-in profile card to the sidebar footer and make it the Profile destination, replacing the separate navigation button while preserving Ctrl+4, pane focus and double-tap-to-top.

- Implement connected conversation rendering with causal oldest-first branches, explicit parent links/opened-message state, unavailable gaps and local loading/retry controls. Preserve deeper branches on refresh, viewport/selection/control focus and local reactions; add scoped parent/first-reply keys and Return/Undo. Join verified adjacent same-author feed previews while every comment opens its exact URI in conversation context.

- Stop feed/connectivity updates rebuilding every mounted post and restarting media jobs. Update reaction sensitivity in place, skip unchanged connection work, preserve the selected feed during metadata refresh, cancel recycled avatars and recheck queued media cache hits. Distinguish local worker saturation from Bluesky rate limiting.

- Prevent repeated activation of the current conversation from pushing duplicate pages or restarting requests; preserve reading position and navigation between different posts.

- Replace raw content-label headings with wrapping icon chips, readable names, scope and explanation popovers, exact-value copying and label preferences. Add a clearer hidden-content card, native reveal transitions and shared visibility choices across mounted copies; keep labelled content visible by default.

- Keep startup neutral until saved-session lookup resolves; delay loading feedback by 200 ms, use a short native crossfade, and offer a distinct recovery view on lookup errors. Cancel startup timers and stale callbacks on close.

- Fill Search with a readable, viewport-sized prompt and loading/empty/error states; preserve one scroller, keep retry/empty-page loading available, and restore the prompt when clearing a query.

- Keep a single visible overflow menu when hiding, showing or resizing the sidebar; route F10 to its current location and close popovers when their menu is hidden.

- Simplify Preferences into Reading, Updates, Storage and Authentication; move Sign out from the overflow menu to the final authentication group, preserving confirmation and return focus on cancellation.

- Preserve saved post content offline and open new/reply/quote drafts without a connection; restore drafts reliably even after many cleared drafts.
- Add a private bounded disk image cache, restart/offline loading, corruption recovery and sign-out cleanup with late-download invalidation.
- Load pinned-feed snapshots before network requests, keep server failures separate from offline state, update account action sensitivity on connectivity changes, and reconcile visible notification read state.
- Retire the bootstrap prompt/runner and consolidate maintenance documentation, implementation evidence and the future roadmap.

- Fix the navigation toggle in wide windows; bind all page buttons to real sidebar visibility, use a closable narrow-window overlay, and preserve content while hiding/showing navigation.

- Move Preferences and About into the header overflow menu, and credit Nick Richards in About, creator credits and AppStream metadata.

- Compose profile details, complete biography, controls, filters and virtualised posts into one scrolling page; transition to a compact profile identity in the toolbar while reading.
- Scroll search fields with results, retain field state/focus through list recycling, and keep long image descriptions reachable in the image dialog.
- Preserve header and post reading positions through top/Undo, refresh and Back; retain native keyboard indices and paging for empty and populated pages.

- Adopt the refined Open Loom app icon and matching symbolic artwork; remove discarded concepts, superseded previews and obsolete icon screenshots.
- Refresh stale visible feeds and notifications while active, respecting connection cost, limited connectivity, power saver, suspend/resume and retry backoff. Preserve reading position with a new-posts banner and Undo.
- Add double-tap/click to top, touch pull-to-refresh, reversible jumps and reactions, native main menus and complete context-aware keyboard navigation with shared shortcut help.
- Keep cached pages and feed choices available on costly/offline startup; pause automatic paging and image downloads while retaining explicit loading actions.

- Open conversations by activating post tiles and quoted cards; remove separate Open/Read controls while preserving profiles, links, image viewers, text selection and reactions.
- Load earlier messages and deeper reply branches as needed, with bounded merging, retry controls, selected-post focus and preserved reaction state.
- Apply consistent inner padding to post and quote content; move image-browser actions into the native viewer.

- Require Python 3.14 and Ruff 0.17.2; expand lint/security/async checks and add a single offline lint command for all sources, tests and helpers.
- Reduce feed-model allocations with slotted dataclasses; simplify ISO timestamp parsing and clarify worker-loop shutdown, contexts and GUI smoke results.
- Stream wheel checksum validation and keep it effective under optimized Python. Isolate and clean up temporary demo drafts.

- Autoload pages near the end of Home, profile feeds, post/people search and notifications, with manual Load more/retry fallback and no automatic retry loop.
- Keep the pager footer in the virtualised list and move scrolling to the full content width. Preserve row identity and scroll position while appending.
- Use dedicated app-password authentication throughout the product documentation and UI. Hide empty image-description sections and irrelevant copy controls.

- Rename the application identity and packaging to com.nedrichards.Skyloom. Remove the obsolete installation, sandbox data, settings and app-specific keyring entries.
- Show labelled posts, quotes, media and profile biographies by default, retaining label notices. Add an optional warning-first preference with in-app reveal controls.

## 0.1.0 — 27 October 2026

- Add a native adaptive GNOME application, original icons and GNOME 51 Flatpak packaging.
- Wire dedicated app-password authentication, refresh persistence in libsecret, offline restore and sign-out.
- Add Following/pinned feeds, threads, likes/reposts with rollback, profiles, follows, mute/block, search and notifications.
- Add text/reply/quote/image composing, Unicode-safe limits/facets, metadata-stripped uploads, alt text and recoverable local drafts.
- Add offline demo, contract/runtime/GUI tests and fixture screenshots.
- Defer DMs, native video, multi-account use and public publication. Live-account acceptance remains unverified.

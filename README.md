# Skyloom

A native GNOME client for Bluesky, built with GTK 4, libadwaita and Python.
A personal project by Nick Richards, independent of Bluesky.

![Skyloom with invented demo posts](screenshots/showcase/home-1280-light.png)

The bits of Bluesky I use work fine. DMs and multiple accounts are not included.

## Install and launch

Download the Flatpak bundle for your architecture (x86_64 or aarch64) from the [0.1.2 release](https://github.com/nedrichards/skyloom/releases/tag/v0.1.2), then install it:

```sh
flatpak install --user ~/Downloads/com.nedrichards.Skyloom-0.1.2-x86_64.flatpak
flatpak run com.nedrichards.Skyloom
```

On ARM64, use `aarch64` in place of `x86_64` in the bundle filename.

For local builds, see [development](docs/DEVELOPMENT.md#flatpak).

Explore invented data without an account or network:

```sh
flatpak run com.nedrichards.Skyloom --demo
```

Demo actions stay local and do not change account preferences.

## Sign in

Create a **dedicated app password** in [Bluesky settings](https://bsky.app/settings/app-passwords).
Enter your handle and that app password in Skyloom. **Never enter your main
account password.** For another PDS, set its HTTPS address under Custom server.

Sessions are saved in your login keyring. Unlock it and retry if unavailable;
there is no plaintext fallback. Sign out in Preferences removes local account
data and the saved session. If offline, server revocation may fail; you can also
revoke the app password in Bluesky.
If local cleanup fails, retry sign-out in Preferences. Skyloom keeps the saved
session until cleanup succeeds.

## Using Skyloom

- Choose a feed from the Home header. Use “Manage feeds in Bluesky…” in the
  main menu to reorder or remove saved feeds on the website; restart Skyloom
  afterwards to reload those preferences. Native feed editing is not yet available. Open a post to read its conversation;
  Alt+Left returns to your reading position.
- Choose New post from the main menu or press Ctrl+N to compose. Ctrl+Enter
  publishes and Ctrl+R refreshes. Attach up to four
  JPEG/PNG images or one MP4 video, with descriptions. Videos must use H.264
  video and AAC audio, at most 10 minutes and 300 MB. Failed publishing preserves the draft;
  after a timeout, check your profile before retrying.
  For a video post, Cancel upload keeps the draft until post creation begins.
- New-post notifications keep your reading position. Go to top jumps to the
  newest posts. A “Where you left off” marker identifies the previous position
  when it remains in the feed, and Undo returns there. Double-click or double-tap
  Home or the selected feed tab, or use Ctrl+Home, to fetch the newest page.
- Select a conversation position pill on Home to preview a reply’s parent when
  that post is already in the feed. Open conversation continues into the thread.
- Delete your own posts from their post menu. Deletion asks for confirmation and
  cannot be undone; a placeholder preserves the conversation and reading position.
- Save posts from their menu and find them in Bookmarks. Bookmarks are private
  and synchronise with Bluesky.
- Your post menu also opens reply and quote controls. On replies to your thread,
  hide a reply; on quotes of your posts, detach the quote. Restore these from the
  original post's controls. Hidden replies can still be opened directly.
- Videos show a preview in the feed. Select Play video for inline native playback
  with sound and playback controls. Only one video plays at a time; leaving its
  row stops playback. A seekable video can offer Resume at the previous position
  during the same session. There is no feed autoplay.
- Preferences controls appearance, downloads and labelled-content warnings.
  Enable “Always show alt text” under Reading for descriptions below feed images
  (off by default). Open an image to read or copy its description at any time.
  Use the zoom buttons, +/−, or Ctrl+scroll to zoom. Press 0 to fit or 1 for
  100% of the decoded size.
  Drag or scroll to pan when zoomed. The description scrolls independently
  and can be hidden with the description button.
  Multi-image posts show a compact grid. Select any thumbnail to open that
  image fitted with its own description. Use Previous and Next in the viewer
  header or the left and right arrow keys while fitted.
  For larger galleries, **View all photos** opens the full set from the post.
  When Skyloom cannot display an attachment, **Open post in Bluesky** opens
  the source post in your browser.
  Labelled content is visible by default; explicit mutes and blocks remain separate.
- Select a link, mention or hashtag in a post to open its destination in your
  browser. Drag across post text to select it, then press Ctrl+C to copy it.
  On a link card, select **Link details** to read the full description,
  inspect the address or copy the link without opening the website.
- In Notifications, use the header menu to show **All**, **Read** or **Unread**.
  Choose **Load more** to check older pages when there are no matches. The tick
  marks all notifications through the last load as seen, regardless of filter.
- In Notifications, open a reply, mention or quote to read that post. Likes and
  reposts lead to the affected post when available. Other events open the
  account's profile. Hover over a post or notification time for the local date
  and time.
- Open your profile to edit its name, description and images. Select follower or
  following counts on any profile to browse people.
- Use F1 or Ctrl+? for keyboard help. Preferences and About are in the main menu.

## Privacy

No analytics or custom backend. Automatic downloads respect connection and power
policy; image downloads can be disabled in Preferences. Upload copies remove
image metadata; prepared video copies remove metadata and chapters. Original
files are untouched. Explicit video playback downloads the selected stream,
including on metered connections.

Drafts, prepared media and cached posts stay in private application storage,
without separate encryption. Prepared media remain until sign-out. See
[storage locations](docs/ARCHITECTURE.md#storage-locations-and-retention).

## Development and contributions

Start with [development](docs/DEVELOPMENT.md), [testing](docs/TESTING.md) and
[the roadmap](docs/ROADMAP.md). Bug reports and forks are welcome; see
[contributing](CONTRIBUTING.md) for the project's maintenance approach.

Original code, documentation and artwork are [GPL-3.0-or-later](LICENSE).
AppStream metadata is CC0-1.0; dependencies retain their own licences. See
[licensing details](docs/LICENSING.md) for scope and attribution.

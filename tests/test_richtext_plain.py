"""Plain posts retain escaping and Unicode without facet-offset preparation."""

import unittest

from skyloom.richtext import markup


class PlainMarkupTests(unittest.TestCase):
    def test_plain_unicode_and_markup_characters_are_escaped(self):
        text = "🌤️ <tag a=\"quoted\"> & 'apostrophe'\n👩🏽‍💻 e\u0301"
        expected = "🌤️ &lt;tag a=&quot;quoted&quot;&gt; &amp; &#x27;apostrophe&#x27;\n👩🏽‍💻 e\u0301"
        self.assertEqual(markup(text), expected)
        self.assertEqual(markup(text, []), expected)
        self.assertEqual(markup(text, ()), expected)
        self.assertEqual(markup(""), "")

    def test_first_usable_feature_wins_and_unknown_types_stay_plain(self):
        text = "é <&>"
        features = [
            None,
            {"$type": "other#link", "uri": "https://ignored.invalid"},
            {"$type": "app.bsky.richtext.facet#link", "uri": []},
            {"$type": "app.bsky.richtext.facet#mention", "did": None},
            {"$type": "app.bsky.richtext.facet#tag", "tag": ""},
        ]
        facet = {"index": {"byteStart": 3, "byteEnd": 6}, "features": features}
        self.assertEqual(markup(text, [facet]), "é &lt;&amp;&gt;")
        features.extend(
            [
                {"$type": "app.bsky.richtext.facet#tag", "tag": "a/b"},
                {"$type": "app.bsky.richtext.facet#link", "uri": "https://later.invalid"},
            ]
        )
        self.assertEqual(
            markup(text, [facet]),
            'é <a href="https://bsky.app/hashtag/a%2Fb">&lt;&amp;&gt;</a>',
        )

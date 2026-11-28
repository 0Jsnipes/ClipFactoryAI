import unittest
from datetime import datetime, timezone
from ghl_autopilot import payload, select_accounts

class GHLTests(unittest.TestCase):
    def test_youtube_short(self):
        p = payload("youtube", "a", "u", "https://example.com/clip.mp4", "caption", "title", datetime(2030,1,1,tzinfo=timezone.utc))
        self.assertEqual(p["youtubePostDetails"]["type"], "short")
        self.assertEqual(p["status"], "scheduled")
        self.assertEqual(p["media"][0]["type"], "video/mp4")

    def test_tiktok_only(self):
        p = payload("tiktok", "a", "u", "https://example.com/clip.mp4", "caption", "title", None)
        self.assertEqual(p["status"], "draft")
        self.assertNotIn("youtubePostDetails", p)

    def test_no_instagram(self):
        accounts = [{"id":"a","platform":"tiktok"},{"id":"b","platform":"youtube"},{"id":"c","platform":"instagram"}]
        self.assertEqual(select_accounts(accounts), {"tiktok":"a","youtube":"b"})

    def test_ambiguous_accounts_fail(self):
        with self.assertRaises(ValueError):
            select_accounts([{"id":"a","platform":"tiktok"},{"id":"b","platform":"tiktok"}])

    def test_non_https_rejected(self):
        with self.assertRaises(ValueError):
            payload("youtube","a","u","http://localhost/x.mp4","caption","title",None)

if __name__ == "__main__":
    unittest.main()

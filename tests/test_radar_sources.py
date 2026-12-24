import unittest
from datetime import datetime, timedelta, timezone

from radar.sources import RadarCollector


class RadarHackerNewsSourceTests(unittest.TestCase):
    def test_discovers_only_recent_external_story_urls(self):
        now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
        now_epoch = int(now.timestamp())
        payload = {
            "hits": [
                {
                    "objectID": "101",
                    "title": "Coverage of an open-source AI project",
                    "url": "https://tech-publication.example.org/ai-project",
                    "created_at_i": now_epoch - 3600,
                    "points": 42,
                    "num_comments": 17,
                },
                {
                    "objectID": "102",
                    "title": "Hacker News self post",
                    "url": "https://news.ycombinator.com/item?id=102",
                    "created_at_i": now_epoch - 1800,
                },
                {
                    "objectID": "103",
                    "title": "Old coverage",
                    "url": "https://old.example.net/story",
                    "created_at_i": now_epoch - 90 * 86400,
                },
                {
                    "objectID": "104",
                    "title": "GitHub project link",
                    "url": "https://github.com/acme/project",
                    "created_at_i": now_epoch - 1200,
                },
            ]
        }
        collector = RadarCollector(fetch_json=lambda _url: payload)
        signals = collector._hackernews_signals("generative AI", now)

        self.assertEqual(len(signals), 1)
        signal = signals[0]
        self.assertEqual(signal.topic, "generative ai")
        self.assertEqual(signal.source_type, "hackernews")
        self.assertEqual(signal.source_url, "https://tech-publication.example.org/ai-project")
        self.assertEqual(signal.metrics["points"], 42)
        self.assertIn("discussion_url", signal.raw)

    def test_algolia_search_endpoint_is_used_without_credentials(self):
        captured = []
        collector = RadarCollector(fetch_json=lambda url: captured.append(url) or {"hits": []})
        collector._hackernews_signals("cybersecurity", datetime.now(timezone.utc))
        self.assertEqual(len(captured), 1)
        self.assertIn("hn.algolia.com/api/v1/search_by_date", captured[0])
        self.assertIn("tags=story", captured[0])
        self.assertIn("cybersecurity", captured[0])


if __name__ == "__main__":
    unittest.main()

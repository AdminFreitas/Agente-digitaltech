from __future__ import annotations

import os
from zoneinfo import ZoneInfo

RADAR_TIMEZONE = ZoneInfo(os.getenv("RADAR_TIMEZONE", "America/Sao_Paulo"))
RADAR_UPDATES_PER_DAY = max(1, int(os.getenv("RADAR_UPDATES_PER_DAY", "2")))
RADAR_LOOKBACK_DAYS = max(1, int(os.getenv("RADAR_LOOKBACK_DAYS", "14")))
RADAR_SOURCE_TIMEOUT = max(1, int(os.getenv("RADAR_SOURCE_TIMEOUT", "10")))
RADAR_GITHUB_QUERIES = tuple(
    item.strip()
    for item in os.getenv(
        "RADAR_GITHUB_QUERIES",
        "generative AI,cybersecurity,developer tools,open source database",
    ).split(",")
    if item.strip()
)

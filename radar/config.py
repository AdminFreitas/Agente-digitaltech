from __future__ import annotations

import os
from zoneinfo import ZoneInfo

RADAR_TIMEZONE = ZoneInfo(os.getenv("RADAR_TIMEZONE", "America/Sao_Paulo"))
RADAR_MAX_UPDATES_PER_RUN = max(1, int(os.getenv("RADAR_MAX_UPDATES_PER_RUN", os.getenv("RADAR_UPDATES_PER_DAY", "1"))))
# Alias de compatibilidade para módulos e testes legados. O limite é por execução.
RADAR_UPDATES_PER_DAY = RADAR_MAX_UPDATES_PER_RUN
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

RADAR_HN_QUERIES = tuple(
    item.strip()
    for item in os.getenv(
        "RADAR_HN_QUERIES",
        "generative AI,cybersecurity,developer tools,open source database",
    ).split(",")
    if item.strip()
)

#!/usr/bin/env python3
"""Quick CLI test for the Zen provider.

Run with the same environment as the tray app:
    python3 test_zen.py
"""

import sys
sys.path.insert(0, "/home/caio/Projects/codexbar-linux")

import logging
logging.basicConfig(level=logging.DEBUG, format="%(name)s %(levelname)s %(message)s")

from codexbar_linux.providers.zen import fetch_zen_usage

results = fetch_zen_usage()
for r in results:
    print(f"Provider: {r.provider}")
    print(f"Source:   {r.source}")
    print(f"Error:    {r.error}")
    print(f"Primary:  {r.primary}")
    print(f"Balance:  {r.balance_usd}")
    print(f"Credits:  {r.credits_remaining}")
    print(f"Updated:  {r.updated_at}")

#!/usr/bin/env python3
"""Write the GM relationship map, with one state per route log entry (FR-21)."""

import sys

from rpg_lib import export_main

if __name__ == "__main__":
    sys.exit(export_main("gm"))

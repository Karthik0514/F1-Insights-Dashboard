#!/usr/bin/env python3
"""F1 Insights Dashboard - Streamlit entry point."""

import sys
from pathlib import Path

# Make the src directory importable when launched with:
# streamlit run src/main.py
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from web_app.app import F1DashboardApp


def main():
    app = F1DashboardApp()
    app.run()


if __name__ == "__main__":
    main()

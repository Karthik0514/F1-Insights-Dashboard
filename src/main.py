#!/usr/bin/env python3

import streamlit as st
from web_app.app import F1DashboardApp


def main():
    app = F1DashboardApp()
    app.run()


if __name__ == "__main__":
    main()

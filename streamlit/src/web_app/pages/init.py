"""
Streamlit pages for the F1 dashboard
"""
from .home import HomePage
from .telemetry import TelemetryPage
from .predictions import PredictionsPage
from .simulations import SimulationsPage

__all__ = ['HomePage', 'TelemetryPage', 'PredictionsPage', 'SimulationsPage']
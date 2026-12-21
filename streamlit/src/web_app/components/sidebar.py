import streamlit as st
from typing import Tuple

class Sidebar:
    """Sidebar component for the F1 dashboard"""
    
    def __init__(self):
        pass
    
    def render(self) -> Tuple[int, str, str]:
        """Render the sidebar and return selected values"""
        st.sidebar.title("🏎️ F1 Dashboard Controls")
        
        # Year selection
        years = [2024, 2023, 2022, 2021, 2020]
        selected_year = st.sidebar.selectbox("Select Season", years, index=0)
        
        # Event selection (placeholder - would be populated from API)
        events = [
            "Bahrain Grand Prix", "Saudi Arabian Grand Prix", "Australian Grand Prix",
            "Azerbaijan Grand Prix", "Miami Grand Prix", "Monaco Grand Prix"
        ]
        selected_event = st.sidebar.selectbox("Select Grand Prix", events)
        
        # Session selection
        sessions = ['Race', 'Qualifying', 'Practice 3', 'Practice 2', 'Practice 1']
        selected_session = st.sidebar.selectbox("Select Session", sessions)
        
        # Additional options
        st.sidebar.markdown("---")
        st.sidebar.subheader("Display Options")
        
        show_advanced = st.sidebar.checkbox("Show Advanced Metrics", value=False)
        auto_refresh = st.sidebar.checkbox("Auto-refresh", value=False)
        
        return selected_year, selected_event, selected_session, show_advanced, auto_refresh
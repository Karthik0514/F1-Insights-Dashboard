import streamlit as st
import pandas as pd

class Dashboard:
    """Dashboard layout and component management"""
    
    def __init__(self):
        pass
    
    def render_metrics_row(self, metrics_data: dict):
        """Render a row of metric cards"""
        cols = st.columns(len(metrics_data))
        
        for i, (title, value) in enumerate(metrics_data.items()):
            with cols[i]:
                st.metric(title, value)
    
    def render_two_column_layout(self, left_content, right_content):
        """Render two-column layout"""
        col1, col2 = st.columns(2)
        
        with col1:
            left_content()
        
        with col2:
            right_content()
    
    def render_three_column_layout(self, left_content, middle_content, right_content):
        """Render three-column layout"""
        col1, col2, col3 = st.columns(3)
        
        with col1:
            left_content()
        
        with col2:
            middle_content()
        
        with col3:
            right_content()
    
    def create_card(self, title, content):
        """Create a styled card container"""
        st.markdown(f"""
        <div style='
            border: 1px solid #ddd;
            border-radius: 10px;
            padding: 20px;
            margin: 10px 0;
            background-color: #0E1117;
        '>
            <h3 style='color: #00D2BE; margin-top: 0;'>{title}</h3>
            {content}
        </div>
        """, unsafe_allow_html=True)
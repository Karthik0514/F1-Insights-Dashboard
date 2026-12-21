import streamlit as st

class HomePage:
    """Home page component"""
    
    def render(self):
        """Render the home page"""
        st.markdown("""
        # 🏎️ Welcome to F1 Insights Dashboard
        
        This comprehensive analytics platform provides deep insights into Formula 1 racing data.
        
        ## Features
        
        - **Real-time Telemetry Analysis**: Compare driver performance through detailed telemetry data
        - **Race Strategy Simulation**: Model different race strategies and pit stop scenarios
        - **Machine Learning Predictions**: Predict race outcomes using advanced ML models
        - **Performance Analytics**: Analyze driver and team performance across seasons
        - **Interactive Visualizations**: Explore data through interactive charts and dashboards
        
        ## Getting Started
        
        1. Select a season, grand prix, and session from the sidebar
        2. Explore different analysis tabs for insights
        3. Use simulation tools to model race scenarios
        4. Generate reports for detailed analysis
        
        ## Data Sources
        
        - FastF1 API for real-time telemetry and session data
        - Ergast API for historical race data
        - Custom ML models for predictions and simulations
        """)
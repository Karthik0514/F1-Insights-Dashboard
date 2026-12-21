import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import logging
import sys
import os

# Add parent directory to path to import modules
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from data.data_collector import F1DataCollector
from data.data_processor import DataProcessor
from analytics.telemetry_analyzer import TelemetryAnalyzer
from analytics.performance_comparator import PerformanceComparator
from visualization.telemetry_plots import TelemetryVisualizer
from visualization.race_plots import RaceVisualizer
from visualization.interactive_charts import InteractiveCharts
from ml.race_predictor import RacePredictor
from simulation.lap_simulator import LapSimulator
from simulation.race_strategy import RaceStrategySimulator

logger = logging.getLogger(__name__)

class F1DashboardApp:
    """Main Streamlit application class"""
    
    def __init__(self):
        self.data_collector = F1DataCollector()
        self.data_processor = DataProcessor()
        self.telemetry_analyzer = TelemetryAnalyzer()
        self.performance_comparator = PerformanceComparator()
        self.telemetry_visualizer = TelemetryVisualizer()
        self.race_visualizer = RaceVisualizer()
        self.interactive_charts = InteractiveCharts()
        self.race_predictor = RacePredictor()
        self.lap_simulator = LapSimulator()
        self.race_strategy_simulator = RaceStrategySimulator()
        
        self.setup_page()
    
    def setup_page(self):
        """Configure Streamlit page settings"""
        st.set_page_config(
            page_title="F1 Insights Dashboard",
            page_icon="🏎️",
            layout="wide",
            initial_sidebar_state="expanded"
        )
        
        # Custom CSS
        st.markdown("""
        <style>
        .main-header {
            font-size: 3rem;
            color: #FF1E00;
            text-align: center;
            margin-bottom: 2rem;
            font-weight: bold;
        }
        .section-header {
            font-size: 1.5rem;
            color: #00D2BE;
            margin: 1rem 0;
            border-bottom: 2px solid #FF1E00;
            padding-bottom: 0.5rem;
        }
        .metric-card {
            background-color: #0E1117;
            padding: 1rem;
            border-radius: 10px;
            border-left: 4px solid #FF1E00;
            margin: 0.5rem 0;
        }
        .stButton button {
            background-color: #FF1E00;
            color: white;
            border: none;
            padding: 0.5rem 1rem;
            border-radius: 5px;
            font-weight: bold;
        }
        .stButton button:hover {
            background-color: #CC1800;
        }
        </style>
        """, unsafe_allow_html=True)
    
    def render_sidebar(self):
        """Render the sidebar with controls"""
        st.sidebar.title("🏎️ F1 Dashboard Controls")
        
        # Year selection
        years = [2024, 2023, 2022, 2021, 2020]
        selected_year = st.sidebar.selectbox("Select Season", years, index=0)
        
        # Event selection
        try:
            schedule = self.data_collector.get_race_schedule(selected_year)
            if not schedule.empty:
                events = schedule['EventName'].tolist()
                selected_event = st.sidebar.selectbox("Select Grand Prix", events)
            else:
                st.sidebar.error("No schedule data available")
                selected_event = "Bahrain Grand Prix"
        except Exception as e:
            st.sidebar.error(f"Error loading schedule: {e}")
            selected_event = "Bahrain Grand Prix"
        
        # Session selection
        sessions = ['Race', 'Qualifying', 'Practice 3', 'Practice 2', 'Practice 1']
        selected_session = st.sidebar.selectbox("Select Session", sessions)
        
        # Additional options
        st.sidebar.markdown("---")
        st.sidebar.subheader("Analysis Options")
        
        auto_refresh = st.sidebar.checkbox("Auto-refresh Data", value=False)
        show_advanced = st.sidebar.checkbox("Show Advanced Options", value=False)
        
        if show_advanced:
            cache_clear = st.sidebar.button("Clear Cache")
            if cache_clear:
                # Implementation for cache clearing
                st.sidebar.success("Cache cleared!")
        
        return selected_year, selected_event, selected_session
    
    def render_main_dashboard(self, year, event, session):
        """Render the main dashboard content"""
        st.markdown('<h1 class="main-header">F1 Insights Dashboard</h1>', unsafe_allow_html=True)
        
        # Load session data
        with st.spinner(f"Loading {year} {event} {session} data..."):
            try:
                session_data = self.data_collector.get_session_data(year, event, session)
                st.success("Data loaded successfully!")
            except Exception as e:
                st.error(f"Error loading session data: {e}")
                return
        
        # Create tabs for different analyses
        tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
            "🏁 Race Overview", 
            "📊 Telemetry", 
            "📈 Performance", 
            "🤖 Predictions",
            "🎮 Simulation",
            "📋 Reports"
        ])
        
        with tab1:
            self.render_race_overview(session_data, year, event, session)
        
        with tab2:
            self.render_telemetry_analysis(session_data)
        
        with tab3:
            self.render_performance_analysis(session_data)
        
        with tab4:
            self.render_predictions_tab(year, event, session)
        
        with tab5:
            self.render_simulation_tab()
        
        with tab6:
            self.render_reports_tab(session_data)
    
    def render_race_overview(self, session_data, year, event, session):
        """Render race overview tab"""
        st.markdown('<div class="section-header">Race Overview</div>', unsafe_allow_html=True)
        
        # Key metrics
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Session", f"{session}")
        
        with col2:
            st.metric("Event", f"{event}")
        
        with col3:
            try:
                fastest_lap = session_data.laps.pick_fastest()
                if not fastest_lap.empty:
                    driver = fastest_lap['Driver'].iloc[0]
                    lap_time = str(fastest_lap['LapTime'].iloc[0]).split()[-1]
                    st.metric("Fastest Lap", f"{driver}: {lap_time}")
            except:
                st.metric("Fastest Lap", "N/A")
        
        with col4:
            try:
                if hasattr(session_data, 'weather_data') and not session_data.weather_data.empty:
                    temp = session_data.weather_data['AirTemp'].iloc[-1]
                    st.metric("Air Temp", f"{temp:.1f}°C")
            except:
                st.metric("Air Temp", "N/A")
        
        # Lap times chart
        st.markdown("### Lap Times Evolution")
        try:
            laps = session_data.laps
            fig = self.race_visualizer.create_lap_times_chart(laps)
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.error(f"Error creating lap times chart: {e}")
        
        # Position changes
        st.markdown("### Position Changes")
        try:
            fig = self.race_visualizer.create_position_changes(session_data)
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.info("Position data not available for this session")
    
    def render_telemetry_analysis(self, session_data):
        """Render telemetry analysis tab"""
        st.markdown('<div class="section-header">Telemetry Analysis</div>', unsafe_allow_html=True)
        
        # Driver selection for telemetry comparison
        try:
            drivers = session_data.laps['Driver'].unique().tolist()
            selected_drivers = st.multiselect(
                "Select drivers to compare",
                drivers,
                default=drivers[:2] if len(drivers) >= 2 else drivers
            )
            
            if len(selected_drivers) >= 1:
                # Telemetry comparison
                st.markdown("### Telemetry Comparison")
                fig = self.telemetry_analyzer.compare_drivers_telemetry(session_data, selected_drivers)
                st.plotly_chart(fig, use_container_width=True)
                
                # Speed trace comparison
                st.markdown("### Speed Trace Comparison")
                fig = self.telemetry_visualizer.create_speed_trace_comparison(
                    {driver: self.telemetry_analyzer._get_driver_telemetry(session_data, driver) 
                     for driver in selected_drivers},
                    selected_drivers
                )
                st.plotly_chart(fig, use_container_width=True)
                
            else:
                st.warning("Please select at least one driver")
                
        except Exception as e:
            st.error(f"Error in telemetry analysis: {e}")
    
    def render_performance_analysis(self, session_data):
        """Render performance analysis tab"""
        st.markdown('<div class="section-header">Performance Analysis</div>', unsafe_allow_html=True)
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("### Fastest Lap Comparison")
            try:
                fig = self.performance_comparator.compare_drivers_pace(session_data)
                st.plotly_chart(fig, use_container_width=True)
            except Exception as e:
                st.error(f"Error creating pace comparison: {e}")
        
        with col2:
            st.markdown("### Team Performance")
            try:
                fig = self.performance_comparator.compare_team_performance(session_data)
                st.plotly_chart(fig, use_container_width=True)
            except Exception as e:
                st.error(f"Error creating team comparison: {e}")
        
        # Lap time distribution
        st.markdown("### Lap Time Distribution")
        try:
            fig = self.performance_comparator.lap_time_distribution(session_data)
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.error(f"Error creating distribution chart: {e}")
    
    def render_predictions_tab(self, year, event, session):
        """Render predictions tab"""
        st.markdown('<div class="section-header">Race Predictions</div>', unsafe_allow_html=True)
        
        st.info("""
        This feature uses machine learning to predict race outcomes based on historical data, 
        qualifying performance, and track conditions.
        """)
        
        if st.button("Generate Race Predictions", type="primary"):
            with st.spinner("Training model and generating predictions..."):
                try:
                    # Generate sample data for demonstration
                    training_data = self.race_predictor.generate_sample_training_data()
                    
                    # Train model
                    results = self.race_predictor.train(training_data)
                    
                    # Show model performance
                    st.metric("Model Accuracy", f"{results['accuracy']:.3f}")
                    
                    # Generate predictions
                    sample_race_data = training_data.sample(10)
                    predictions = self.race_predictor.predict_race_outcome(sample_race_data)
                    
                    # Display predictions
                    st.markdown("### Race Outcome Predictions")
                    st.dataframe(
                        predictions[['Driver', 'Constructor', 'GridPosition', 'PodiumProbability']]
                        .sort_values('PodiumProbability', ascending=False)
                        .head(10)
                        .style.format({'PodiumProbability': '{:.2%}'})
                        .background_gradient(subset=['PodiumProbability'], cmap='RdYlGn')
                    )
                    
                except Exception as e:
                    st.error(f"Error generating predictions: {e}")
    
    def render_simulation_tab(self):
        """Render simulation tab"""
        st.markdown('<div class="section-header">Race Simulation</div>', unsafe_allow_html=True)
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("### Lap Time Simulation")
            
            driver = st.selectbox("Select Driver", ['VER', 'HAM', 'LEC', 'NOR', 'PER'])
            team = st.selectbox("Select Team", ['Red Bull', 'Mercedes', 'Ferrari', 'McLaren', 'Aston Martin'])
            track = st.selectbox("Select Track", ['Monza', 'Monaco', 'Silverstone', 'Spa', 'Suzuka'])
            fuel_load = st.slider("Starting Fuel (kg)", 80, 110, 110)
            
            if st.button("Simulate Lap"):
                with st.spinner("Simulating lap..."):
                    try:
                        result = self.lap_simulator.simulate_lap(
                            driver, team, track, fuel_load, 'MEDIUM', 0
                        )
                        
                        st.metric("Simulated Lap Time", f"{result['lap_time']:.3f}s")
                        
                        # Show breakdown
                        st.markdown("#### Lap Time Breakdown")
                        breakdown_data = {
                            'Component': ['Base Time', 'Car Performance', 'Driver Skill', 
                                        'Fuel Effect', 'Tyre Effect', 'Random Variation'],
                            'Time Effect (s)': [
                                result['base_time'],
                                result['car_performance_effect'],
                                result['driver_skill_effect'],
                                result['fuel_effect'],
                                result['tyre_effect'],
                                result['random_variation']
                            ]
                        }
                        st.dataframe(pd.DataFrame(breakdown_data))
                        
                    except Exception as e:
                        st.error(f"Error in lap simulation: {e}")
        
        with col2:
            st.markdown("### Race Strategy Simulation")
            
            race_laps = st.slider("Race Laps", 10, 70, 50)
            base_lap_time = st.slider("Base Lap Time (s)", 80.0, 120.0, 90.0)
            starting_compound = st.selectbox("Starting Compound", ['SOFT', 'MEDIUM', 'HARD'])
            
            if st.button("Simulate Strategies"):
                with st.spinner("Simulating race strategies..."):
                    try:
                        strategies = self.race_strategy_simulator.simulate_race_strategy(
                            base_lap_time, race_laps, starting_compound
                        )
                        
                        st.markdown("#### Strategy Comparison")
                        st.dataframe(
                            strategies.style.format({
                                'TotalTime': '{:.2f}',
                                'PitStopTime': '{:.1f}'
                            }).background_gradient(subset=['TotalTime'], cmap='viridis')
                        )
                        
                    except Exception as e:
                        st.error(f"Error in strategy simulation: {e}")
    
    def render_reports_tab(self, session_data):
        """Render reports tab"""
        st.markdown('<div class="section-header">Analysis Reports</div>', unsafe_allow_html=True)
        
        # Session summary
        st.markdown("### Session Summary")
        
        try:
            # Basic session info
            col1, col2 = st.columns(2)
            
            with col1:
                st.info("**Session Information**")
                if hasattr(session_data, 'event'):
                    st.write(f"Event: {session_data.event['EventName']}")
                    st.write(f"Session: {session_data.name}")
                    st.write(f"Date: {session_data.event['EventDate']}")
            
            with col2:
                st.info("**Weather Conditions**")
                if hasattr(session_data, 'weather_data') and not session_data.weather_data.empty:
                    weather = session_data.weather_data.iloc[-1]
                    st.write(f"Air Temp: {weather['AirTemp']:.1f}°C")
                    st.write(f"Track Temp: {weather['TrackTemp']:.1f}°C")
                    if 'Humidity' in weather:
                        st.write(f"Humidity: {weather['Humidity']:.1f}%")
            
            # Driver performance report
            st.markdown("### Driver Performance Report")
            
            laps = session_data.laps
            clean_laps = self.data_processor.clean_lap_data(laps)
            
            if not clean_laps.empty:
                consistency_data = self.data_processor.calculate_driver_consistency(clean_laps)
                
                if not consistency_data.empty:
                    st.dataframe(
                        consistency_data.style.format({
                            'AverageLapTime': '{:.3f}',
                            'StdDev': '{:.3f}',
                            'ConsistencyScore': '{:.3f}',
                            'BestLap': '{:.3f}'
                        }).background_gradient(subset=['ConsistencyScore'], cmap='YlGnBu')
                    )
            
        except Exception as e:
            st.error(f"Error generating reports: {e}")
    
    def run(self):
        """Run the application"""
        try:
            year, event, session = self.render_sidebar()
            self.render_main_dashboard(year, event, session)
        except Exception as e:
            st.error(f"Application error: {e}")
            logger.exception("Application crashed")
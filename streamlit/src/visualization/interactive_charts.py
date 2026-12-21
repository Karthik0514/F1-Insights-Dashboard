import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class InteractiveCharts:
    """Creates interactive charts for the dashboard"""
    
    def __init__(self):
        self.team_colors = {
            'Red Bull': '#0600EF', 'Ferrari': '#DC0000', 'Mercedes': '#00D2BE',
            'McLaren': '#FF8700', 'Alpine': '#0090FF', 'Aston Martin': '#006F62',
            'AlphaTauri': '#2B4562', 'Alfa Romeo': '#900000', 'Haas': '#FFFFFF',
            'Williams': '#005AFF'
        }
    
    def create_interval_chart(self, session_data) -> go.Figure:
        """Create interval chart showing gaps between drivers"""
        try:
            # Calculate intervals
            laps = session_data.laps
            leader_laps = laps.pick_fastest()
            if leader_laps.empty:
                return self._create_empty_plot("No leader data available")
            
            leader_time = leader_laps['LapTime'].iloc[0].total_seconds()
            
            intervals = []
            for driver in session_data.drivers:
                driver_lap = laps.pick_driver(driver).pick_fastest()
                if not driver_lap.empty:
                    driver_time = driver_lap['LapTime'].iloc[0].total_seconds()
                    interval = driver_time - leader_time
                    intervals.append({
                        'Driver': driver,
                        'Interval': interval,
                        'Team': driver_lap['Team'].iloc[0] if 'Team' in driver_lap else 'Unknown'
                    })
            
            intervals_df = pd.DataFrame(intervals).sort_values('Interval')
            
            fig = px.bar(
                intervals_df,
                x='Driver',
                y='Interval',
                color='Team',
                color_discrete_map=self.team_colors,
                title='Interval to Leader',
                labels={'Interval': 'Time Behind Leader (seconds)'}
            )
            
            fig.update_layout(height=500)
            return fig
            
        except Exception as e:
            logger.error(f"Error creating interval chart: {e}")
            return self._create_empty_plot("Error creating interval chart")
    
    def create_pace_distribution(self, session_data) -> go.Figure:
        """Create distribution of lap times by driver"""
        try:
            laps = session_data.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            if clean_laps.empty:
                return self._create_empty_plot("No lap time data available")
            
            fig = px.box(
                clean_laps,
                x='Driver',
                y='LapTimeSeconds',
                color='Team',
                color_discrete_map=self.team_colors,
                title='Lap Time Distribution by Driver',
                points=False
            )
            
            fig.update_layout(
                xaxis_title="Driver",
                yaxis_title="Lap Time (seconds)",
                height=500
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating pace distribution: {e}")
            return self._create_empty_plot("Error creating pace distribution")
    
    def create_qualifying_comparison(self, session_data) -> go.Figure:
        """Create qualifying session comparison"""
        try:
            # Get qualifying results
            results = session_data.results
            if results.empty:
                return self._create_empty_plot("No qualifying results available")
            
            fig = px.bar(
                results,
                x='Driver',
                y='Q1',
                color='Team',
                color_discrete_map=self.team_colors,
                title='Qualifying Performance',
                labels={'Q1': 'Q1 Time (seconds)'}
            )
            
            fig.update_layout(height=500)
            return fig
            
        except Exception as e:
            logger.error(f"Error creating qualifying comparison: {e}")
            return self._create_empty_plot("Error creating qualifying comparison")
    
    def create_strategy_simulation_chart(self, strategy_data: pd.DataFrame) -> go.Figure:
        """Visualize different race strategies"""
        if strategy_data.empty:
            return self._create_empty_plot("No strategy data available")
        
        fig = go.Figure()
        
        for _, strategy in strategy_data.iterrows():
            fig.add_trace(
                go.Scatter(
                    x=[strategy['PitStops'], strategy['PitStops']],
                    y=[0, strategy['TotalTime']],
                    mode='markers+text',
                    marker=dict(size=15),
                    name=strategy['Strategy'],
                    text=strategy['Strategy'],
                    textposition='middle right',
                    hovertemplate=(
                        f"<b>{strategy['Strategy']}</b><br>" +
                        f"Pit Stops: {strategy['PitStops']}<br>" +
                        f"Total Time: {strategy['TotalTime']:.2f}s<br>" +
                        "<extra></extra>"
                    )
                )
            )
        
        fig.update_layout(
            title="Race Strategy Comparison",
            xaxis_title="Number of Pit Stops",
            yaxis_title="Total Race Time (seconds)",
            height=500,
            showlegend=False
        )
        
        return fig
    
    def create_temperature_analysis(self, weather_data: pd.DataFrame) -> go.Figure:
        """Analyze temperature impact on performance"""
        if weather_data.empty:
            return self._create_empty_plot("No weather data available")
        
        fig = make_subplots(
            rows=2, cols=1,
            subplot_titles=['Track Temperature', 'Air Temperature'],
            shared_xaxes=True
        )
        
        fig.add_trace(
            go.Scatter(
                x=weather_data['Time'],
                y=weather_data['TrackTemp'],
                name='Track Temp',
                line=dict(color='red', width=2)
            ),
            row=1, col=1
        )
        
        fig.add_trace(
            go.Scatter(
                x=weather_data['Time'],
                y=weather_data['AirTemp'],
                name='Air Temp',
                line=dict(color='blue', width=2)
            ),
            row=2, col=1
        )
        
        fig.update_layout(
            height=600,
            title="Temperature Analysis",
            showlegend=False
        )
        
        fig.update_yaxes(title_text="Track Temp (°C)", row=1, col=1)
        fig.update_yaxes(title_text="Air Temp (°C)", row=2, col=1)
        fig.update_xaxes(title_text="Time", row=2, col=1)
        
        return fig
    
    def create_driver_standings_chart(self, standings_data: pd.DataFrame) -> go.Figure:
        """Create driver standings visualization"""
        if standings_data.empty:
            return self._create_empty_plot("No standings data available")
        
        fig = px.bar(
            standings_data,
            x='Driver',
            y='Points',
            color='Constructor',
            color_discrete_map=self.team_colors,
            title='Driver Championship Standings',
            hover_data=['Wins', 'Podiums']
        )
        
        fig.update_layout(height=500)
        return fig
    
    def create_constructor_standings_chart(self, standings_data: pd.DataFrame) -> go.Figure:
        """Create constructor standings visualization"""
        if standings_data.empty:
            return self._create_empty_plot("No constructor standings available")
        
        fig = px.bar(
            standings_data,
            x='Constructor',
            y='Points',
            color='Constructor',
            color_discrete_map=self.team_colors,
            title='Constructor Championship Standings',
            hover_data=['Wins']
        )
        
        fig.update_layout(height=500)
        return fig
    
    def _create_empty_plot(self, message: str) -> go.Figure:
        """Create an empty plot with a message"""
        fig = go.Figure()
        fig.add_annotation(
            text=message,
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=16, color="gray")
        )
        fig.update_layout(
            height=400,
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False)
        )
        return fig
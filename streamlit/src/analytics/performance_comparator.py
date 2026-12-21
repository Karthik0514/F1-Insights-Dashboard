import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class PerformanceComparator:
    """Compares performance between drivers, teams, and sessions"""
    
    def __init__(self):
        self.team_colors = {
            'Red Bull': '#0600EF', 'Ferrari': '#DC0000', 'Mercedes': '#00D2BE',
            'McLaren': '#FF8700', 'Alpine': '#0090FF', 'Aston Martin': '#006F62',
            'AlphaTauri': '#2B4562', 'Alfa Romeo': '#900000', 'Haas': '#FFFFFF',
            'Williams': '#005AFF'
        }
    
    def compare_drivers_pace(self, session) -> go.Figure:
        """Compare lap times between all drivers"""
        try:
            laps = session.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            # Get fastest lap for each driver
            fastest_laps = []
            for driver in clean_laps['Driver'].unique():
                driver_laps = clean_laps[clean_laps['Driver'] == driver]
                fastest_lap = driver_laps.nsmallest(1, 'LapTimeSeconds')
                if not fastest_lap.empty:
                    fastest_laps.append(fastest_lap.iloc[0])
            
            fastest_df = pd.DataFrame(fastest_laps)
            
            if fastest_df.empty:
                return self._create_empty_plot("No lap data available")
            
            # Sort by lap time
            fastest_df = fastest_df.sort_values('LapTimeSeconds')
            
            # Create bar chart
            fig = px.bar(
                fastest_df,
                x='Driver',
                y='LapTimeSeconds',
                title='Fastest Lap Comparison',
                color='Driver',
                color_discrete_map=self.team_colors
            )
            
            fig.update_layout(
                xaxis_title="Driver",
                yaxis_title="Lap Time (seconds)",
                showlegend=False
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error comparing driver pace: {e}")
            return self._create_empty_plot("Error analyzing pace data")
    
    def compare_team_performance(self, session) -> go.Figure:
        """Compare performance between teams"""
        try:
            laps = session.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            # Calculate average lap time per team
            team_performance = []
            for team in clean_laps['Team'].unique():
                team_laps = clean_laps[clean_laps['Team'] == team]
                if len(team_laps) > 0:
                    team_performance.append({
                        'Team': team,
                        'AverageLapTime': team_laps['LapTimeSeconds'].mean(),
                        'BestLapTime': team_laps['LapTimeSeconds'].min(),
                        'DriverCount': team_laps['Driver'].nunique()
                    })
            
            team_df = pd.DataFrame(team_performance)
            
            if team_df.empty:
                return self._create_empty_plot("No team data available")
            
            # Sort by average lap time
            team_df = team_df.sort_values('AverageLapTime')
            
            # Create bar chart
            fig = px.bar(
                team_df,
                x='Team',
                y='AverageLapTime',
                title='Team Performance Comparison (Average Lap Time)',
                color='Team',
                color_discrete_map=self.team_colors
            )
            
            fig.update_layout(
                xaxis_title="Team",
                yaxis_title="Average Lap Time (seconds)",
                showlegend=False
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error comparing team performance: {e}")
            return self._create_empty_plot("Error analyzing team data")
    
    def lap_time_distribution(self, session) -> go.Figure:
        """Show lap time distribution for all drivers"""
        try:
            laps = session.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            if clean_laps.empty:
                return self._create_empty_plot("No lap data available")
            
            # Create violin plot
            fig = px.violin(
                clean_laps,
                y='LapTimeSeconds',
                x='Driver',
                color='Driver',
                title='Lap Time Distribution by Driver',
                box=True,
                points=False
            )
            
            fig.update_layout(
                xaxis_title="Driver",
                yaxis_title="Lap Time (seconds)",
                showlegend=False
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating lap time distribution: {e}")
            return self._create_empty_plot("Error creating distribution plot")
    
    def _create_empty_plot(self, message: str) -> go.Figure:
        """Create an empty plot with a message"""
        fig = go.Figure()
        fig.add_annotation(
            text=message,
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=16)
        )
        fig.update_layout(height=400)
        return fig
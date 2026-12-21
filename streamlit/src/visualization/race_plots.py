import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class RaceVisualizer:
    """Creates race-specific visualizations"""
    
    def __init__(self):
        self.team_colors = {
            'Red Bull': '#0600EF', 'Ferrari': '#DC0000', 'Mercedes': '#00D2BE',
            'McLaren': '#FF8700', 'Alpine': '#0090FF', 'Aston Martin': '#006F62',
            'AlphaTauri': '#2B4562', 'Alfa Romeo': '#900000', 'Haas': '#FFFFFF',
            'Williams': '#005AFF'
        }
    
    def create_lap_times_chart(self, laps_data: pd.DataFrame, 
                             highlight_drivers: List[str] = None) -> go.Figure:
        """Create lap times evolution chart"""
        if laps_data.empty:
            return self._create_empty_plot("No lap data available")
        
        try:
            # Clean data
            clean_laps = laps_data[laps_data['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            if clean_laps.empty:
                return self._create_empty_plot("No valid lap times")
            
            # Create figure
            fig = px.line(
                clean_laps,
                x='LapNumber',
                y='LapTimeSeconds',
                color='Driver',
                title='Lap Times Evolution',
                hover_data=['Driver', 'Team', 'Compound']
            )
            
            # Highlight specific drivers if provided
            if highlight_drivers:
                for trace in fig.data:
                    if trace.name in highlight_drivers:
                        trace.line.width = 3
                    else:
                        trace.line.width = 1
                        trace.opacity = 0.6
            
            fig.update_layout(
                xaxis_title="Lap Number",
                yaxis_title="Lap Time (seconds)",
                height=500,
                hovermode='x unified'
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating lap times chart: {e}")
            return self._create_empty_plot("Error creating chart")
    
    def create_position_changes(self, session) -> go.Figure:
        """Create position changes throughout the race"""
        try:
            fig = go.Figure()
            
            # Get position data
            pos_data = session.pos_data
            drivers = session.drivers
            
            for driver in drivers:
                driver_data = pos_data[driver]
                color = self._get_driver_color(driver, session)
                
                fig.add_trace(
                    go.Scatter(
                        x=driver_data['LapNumber'],
                        y=driver_data['Position'],
                        name=driver,
                        line=dict(color=color, width=2),
                        mode='lines'
                    )
                )
            
            fig.update_layout(
                title="Position Changes During Race",
                xaxis_title="Lap Number",
                yaxis_title="Position",
                height=500,
                yaxis=dict(autorange='reversed'),  # 1st position at top
                hovermode='x unified'
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating position chart: {e}")
            return self._create_empty_plot("Position data not available")
    
    def create_tyre_strategy_chart(self, laps_data: pd.DataFrame) -> go.Figure:
        """Visualize tyre strategies"""
        if laps_data.empty:
            return self._create_empty_plot("No lap data available")
        
        try:
            # Group by driver and stint to find compound changes
            drivers = laps_data['Driver'].unique()
            
            fig = go.Figure()
            
            for i, driver in enumerate(drivers):
                driver_laps = laps_data[laps_data['Driver'] == driver].sort_values('LapNumber')
                
                # Find stint changes
                stints = []
                current_stint = {'compound': None, 'start_lap': 1, 'end_lap': 1}
                
                for _, lap in driver_laps.iterrows():
                    if lap['Compound'] != current_stint['compound']:
                        # End previous stint
                        if current_stint['compound'] is not None:
                            stints.append(current_stint.copy())
                        
                        # Start new stint
                        current_stint = {
                            'compound': lap['Compound'],
                            'start_lap': lap['LapNumber'],
                            'end_lap': lap['LapNumber']
                        }
                    else:
                        current_stint['end_lap'] = lap['LapNumber']
                
                # Add final stint
                if current_stint['compound'] is not None:
                    stints.append(current_stint)
                
                # Add to plot
                for stint in stints:
                    color = self._get_tyre_color(stint['compound'])
                    fig.add_trace(
                        go.Scatter(
                            x=[stint['start_lap'], stint['end_lap']],
                            y=[driver, driver],
                            mode='lines',
                            line=dict(color=color, width=10),
                            name=f"{driver} - {stint['compound']}",
                            showlegend=False,
                            hovertemplate=(
                                f"<b>{driver}</b><br>" +
                                "Compound: %{customdata[0]}<br>" +
                                "Laps: %{customdata[1]}<br>" +
                                "<extra></extra>"
                            ),
                            customdata=[[stint['compound'], stint['end_lap'] - stint['start_lap'] + 1]]
                        )
                    )
            
            fig.update_layout(
                title="Tyre Strategy Overview",
                xaxis_title="Lap Number",
                yaxis_title="Driver",
                height=600
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating tyre strategy chart: {e}")
            return self._create_empty_plot("Error creating tyre strategy chart")
    
    def create_sector_times_comparison(self, sector_times: Dict[str, Dict]) -> go.Figure:
        """Compare sector times between drivers"""
        if not sector_times:
            return self._create_empty_plot("No sector time data available")
        
        try:
            drivers = list(sector_times.keys())
            sectors = ['Sector1', 'Sector2', 'Sector3']
            
            fig = go.Figure()
            
            for driver in drivers:
                times = []
                for sector in sectors:
                    if sector in sector_times[driver]:
                        times.append(sector_times[driver][sector])
                    else:
                        times.append(0)
                
                color = self._get_driver_color(driver)
                
                fig.add_trace(
                    go.Bar(
                        name=driver,
                        x=sectors,
                        y=times,
                        marker_color=color,
                        hovertemplate=(
                            f"<b>{driver}</b><br>" +
                            "Sector: %{x}<br>" +
                            "Time: %{y:.3f}s<br>" +
                            "<extra></extra>"
                        )
                    )
                )
            
            fig.update_layout(
                title="Sector Times Comparison",
                xaxis_title="Sector",
                yaxis_title="Time (seconds)",
                height=500,
                barmode='group'
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating sector times chart: {e}")
            return self._create_empty_plot("Error creating sector comparison")
    
    def create_driver_performance_radar(self, driver_stats: Dict[str, Dict]) -> go.Figure:
        """Create radar chart for driver performance metrics"""
        if not driver_stats:
            return self._create_empty_plot("No driver statistics available")
        
        try:
            fig = go.Figure()
            
            categories = ['Pace', 'Consistency', 'Qualifying', 'Race Craft', 'Overtaking']
            
            for driver, stats in driver_stats.items():
                values = [
                    stats.get('pace', 0),
                    stats.get('consistency', 0),
                    stats.get('qualifying', 0),
                    stats.get('race_craft', 0),
                    stats.get('overtaking', 0)
                ]
                
                color = self._get_driver_color(driver)
                
                fig.add_trace(
                    go.Scatterpolar(
                        r=values + [values[0]],  # Close the radar
                        theta=categories + [categories[0]],
                        fill='toself',
                        name=driver,
                        line=dict(color=color),
                        opacity=0.7
                    )
                )
            
            fig.update_layout(
                polar=dict(
                    radialaxis=dict(
                        visible=True,
                        range=[0, 100]
                    )
                ),
                title="Driver Performance Radar",
                height=500
            )
            
            return fig
            
        except Exception as e:
            logger.error(f"Error creating radar chart: {e}")
            return self._create_empty_plot("Error creating performance radar")
    
    def _get_driver_color(self, driver: str, session=None) -> str:
        """Get color for driver"""
        driver_colors = {
            'VER': '#0600EF', 'PER': '#0600EF',
            'LEC': '#DC0000', 'SAI': '#DC0000',
            'HAM': '#00D2BE', 'RUS': '#00D2BE',
            'NOR': '#FF8700', 'PIA': '#FF8700',
            'ALO': '#006F62', 'STR': '#006F62'
        }
        return driver_colors.get(driver, '#888888')
    
    def _get_tyre_color(self, compound: str) -> str:
        """Get color for tyre compound"""
        compound_colors = {
            'SOFT': '#FF3333',    # Red
            'MEDIUM': '#FFD700',  # Yellow/Gold
            'HARD': '#FFFFFF',    # White
            'INTERMEDIATE': '#00FF00',  # Green
            'WET': '#0000FF'      # Blue
        }
        return compound_colors.get(compound, '#888888')
    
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
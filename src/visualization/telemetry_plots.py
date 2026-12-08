import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class TelemetryVisualizer:
    """Creates telemetry visualization plots"""
    
    def __init__(self):
        self.team_colors = {
            'VER': '#0600EF', 'PER': '#0600EF',  # Red Bull
            'LEC': '#DC0000', 'SAI': '#DC0000',  # Ferrari
            'HAM': '#00D2BE', 'RUS': '#00D2BE',  # Mercedes
            'NOR': '#FF8700', 'PIA': '#FF8700',  # McLaren
            'ALO': '#006F62', 'STR': '#006F62',  # Aston Martin
            'GAS': '#2B4562', 'TSU': '#2B4562',  # AlphaTauri
            'BOT': '#900000', 'ZHO': '#900000',  # Alfa Romeo
            'MAG': '#FFFFFF', 'HUL': '#FFFFFF',  # Haas
            'ALB': '#005AFF', 'SAR': '#005AFF'   # Williams
        }
    
    def create_telemetry_comparison(self, telemetry_data: Dict[str, pd.DataFrame], 
                                  drivers: List[str]) -> go.Figure:
        """Create comprehensive telemetry comparison plot"""
        if not drivers:
            return self._create_empty_plot("No drivers selected")
        
        fig = make_subplots(
            rows=4, cols=1,
            subplot_titles=['Speed (km/h)', 'Throttle (%)', 'Brake', 'Gear'],
            vertical_spacing=0.05,
            shared_xaxes=True
        )
        
        for driver in drivers:
            if driver not in telemetry_data or telemetry_data[driver].empty:
                continue
                
            telemetry = telemetry_data[driver]
            color = self.team_colors.get(driver, '#888888')
            
            # Speed
            fig.add_trace(
                go.Scatter(
                    x=telemetry['Distance'], 
                    y=telemetry['Speed'],
                    name=driver,
                    line=dict(color=color, width=2),
                    legendgroup=driver,
                    showlegend=True
                ),
                row=1, col=1
            )
            
            # Throttle
            fig.add_trace(
                go.Scatter(
                    x=telemetry['Distance'], 
                    y=telemetry['Throttle'],
                    name=f'{driver} Throttle',
                    line=dict(color=color, width=2),
                    legendgroup=driver,
                    showlegend=False
                ),
                row=2, col=1
            )
            
            # Brake
            fig.add_trace(
                go.Scatter(
                    x=telemetry['Distance'], 
                    y=telemetry['Brake'],
                    name=f'{driver} Brake',
                    line=dict(color=color, width=2),
                    legendgroup=driver,
                    showlegend=False
                ),
                row=3, col=1
            )
            
            # Gear
            fig.add_trace(
                go.Scatter(
                    x=telemetry['Distance'], 
                    y=telemetry['nGear'],
                    name=f'{driver} Gear',
                    line=dict(color=color, width=2),
                    legendgroup=driver,
                    showlegend=False
                ),
                row=4, col=1
            )
        
        fig.update_layout(
            height=800,
            title_text="Driver Telemetry Comparison",
            hovermode='x unified',
            showlegend=True
        )
        
        # Update y-axis labels
        fig.update_yaxes(title_text="Speed (km/h)", row=1, col=1)
        fig.update_yaxes(title_text="Throttle (%)", row=2, col=1)
        fig.update_yaxes(title_text="Brake", row=3, col=1)
        fig.update_yaxes(title_text="Gear", row=4, col=1)
        fig.update_xaxes(title_text="Distance (m)", row=4, col=1)
        
        return fig
    
    def create_speed_trace_comparison(self, telemetry_data: Dict[str, pd.DataFrame],
                                    drivers: List[str]) -> go.Figure:
        """Create speed trace comparison plot"""
        fig = go.Figure()
        
        for driver in drivers:
            if driver not in telemetry_data or telemetry_data[driver].empty:
                continue
                
            telemetry = telemetry_data[driver]
            color = self.team_colors.get(driver, '#888888')
            
            fig.add_trace(
                go.Scatter(
                    x=telemetry['Distance'],
                    y=telemetry['Speed'],
                    name=driver,
                    line=dict(color=color, width=2),
                    hovertemplate=(
                        f"<b>{driver}</b><br>" +
                        "Distance: %{x:.0f}m<br>" +
                        "Speed: %{y:.1f} km/h<br>" +
                        "<extra></extra>"
                    )
                )
            )
        
        fig.update_layout(
            title="Speed Trace Comparison",
            xaxis_title="Distance (m)",
            yaxis_title="Speed (km/h)",
            height=500,
            hovermode='x unified'
        )
        
        return fig
    
    def create_throttle_brake_plot(self, telemetry_data: pd.DataFrame, 
                                 driver: str) -> go.Figure:
        """Create throttle and brake analysis for a single driver"""
        if telemetry_data.empty:
            return self._create_empty_plot("No telemetry data available")
        
        fig = make_subplots(
            rows=2, cols=1,
            subplot_titles=['Throttle Application', 'Brake Application'],
            shared_xaxes=True
        )
        
        color = self.team_colors.get(driver, '#888888')
        
        # Throttle
        fig.add_trace(
            go.Scatter(
                x=telemetry_data['Distance'],
                y=telemetry_data['Throttle'],
                name='Throttle',
                line=dict(color='green', width=2),
                fill='tozeroy',
                fillcolor='rgba(0, 255, 0, 0.2)'
            ),
            row=1, col=1
        )
        
        # Brake
        fig.add_trace(
            go.Scatter(
                x=telemetry_data['Distance'],
                y=telemetry_data['Brake'],
                name='Brake',
                line=dict(color='red', width=2),
                fill='tozeroy',
                fillcolor='rgba(255, 0, 0, 0.2)'
            ),
            row=2, col=1
        )
        
        fig.update_layout(
            height=600,
            title=f"Throttle & Brake Analysis - {driver}",
            showlegend=False
        )
        
        fig.update_yaxes(title_text="Throttle (%)", row=1, col=1, range=[0, 100])
        fig.update_yaxes(title_text="Brake", row=2, col=1, range=[0, 100])
        fig.update_xaxes(title_text="Distance (m)", row=2, col=1)
        
        return fig
    
    def create_gear_analysis(self, telemetry_data: pd.DataFrame, 
                           driver: str) -> go.Figure:
        """Create gear usage analysis"""
        if telemetry_data.empty:
            return self._create_empty_plot("No telemetry data available")
        
        fig = go.Figure()
        
        color = self.team_colors.get(driver, '#888888')
        
        fig.add_trace(
            go.Scatter(
                x=telemetry_data['Distance'],
                y=telemetry_data['nGear'],
                name='Gear',
                line=dict(color=color, width=3),
                mode='lines'
            )
        )
        
        fig.update_layout(
            title=f"Gear Usage - {driver}",
            xaxis_title="Distance (m)",
            yaxis_title="Gear",
            height=400,
            yaxis=dict(tickmode='linear', dtick=1)
        )
        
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
import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
import plotly.graph_objects as go
from plotly.subplots import make_subplots

class TelemetryAnalyzer:
    """Analyzes and compares telemetry data"""
    
    def compare_drivers_telemetry(self, session, drivers: List[str]) -> go.Figure:
        """Compare telemetry between multiple drivers"""
        fig = make_subplots(
            rows=4, cols=1,
            subplot_titles=['Speed', 'Throttle', 'Brake', 'Gear'],
            vertical_spacing=0.05
        )
        
        colors = ['#FF1E00', '#00D2BE', '#FFF500', '#FFFFFF']  # F1 team colors
        
        for i, driver in enumerate(drivers):
            try:
                telemetry = self._get_driver_telemetry(session, driver)
                
                # Speed
                fig.add_trace(
                    go.Scatter(x=telemetry['Distance'], y=telemetry['Speed'],
                              name=f'{driver} Speed', line=dict(color=colors[i])),
                    row=1, col=1
                )
                
                # Throttle
                fig.add_trace(
                    go.Scatter(x=telemetry['Distance'], y=telemetry['Throttle'],
                              name=f'{driver} Throttle', line=dict(color=colors[i])),
                    row=2, col=1
                )
                
                # Brake
                fig.add_trace(
                    go.Scatter(x=telemetry['Distance'], y=telemetry['Brake'],
                              name=f'{driver} Brake', line=dict(color=colors[i])),
                    row=3, col=1
                )
                
                # Gear
                fig.add_trace(
                    go.Scatter(x=telemetry['Distance'], y=telemetry['nGear'],
                              name=f'{driver} Gear', line=dict(color=colors[i])),
                    row=4, col=1
                )
                
            except Exception as e:
                print(f"Error processing driver {driver}: {e}")
        
        fig.update_layout(height=800, showlegend=True, title_text="Driver Telemetry Comparison")
        return fig
    
    def calculate_sector_times(self, session, driver: str) -> Dict[str, float]:
        """Calculate sector times for a driver"""
        laps = session.laps.pick_driver(driver)
        fastest_lap = laps.pick_fastest()
        
        return {
            'Sector1': fastest_lap['Sector1Time'].total_seconds(),
            'Sector2': fastest_lap['Sector2Time'].total_seconds(),
            'Sector3': fastest_lap['Sector3Time'].total_seconds(),
            'Total': fastest_lap['LapTime'].total_seconds()
        }
    
    def _get_driver_telemetry(self, session, driver: str) -> pd.DataFrame:
        """Helper method to get driver telemetry"""
        lap = session.laps.pick_driver(driver).pick_fastest()
        return lap.get_telemetry()
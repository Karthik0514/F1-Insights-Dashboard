import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class DataProcessor:
    """Processes and cleans F1 data for analysis"""
    
    def __init__(self):
        self.team_colors = {
            'Red Bull': '#0600EF', 'Ferrari': '#DC0000', 'Mercedes': '#00D2BE',
            'McLaren': '#FF8700', 'Alpine': '#0090FF', 'Aston Martin': '#006F62',
            'AlphaTauri': '#2B4562', 'Alfa Romeo': '#900000', 'Haas': '#FFFFFF',
            'Williams': '#005AFF'
        }
    
    def clean_lap_data(self, laps_data: pd.DataFrame) -> pd.DataFrame:
        """Clean and preprocess lap data"""
        if laps_data.empty:
            return laps_data
        
        df = laps_data.copy()
        
        # Remove invalid lap times
        df = df[df['LapTime'].notna()]
        
        # Convert lap time to seconds for easier analysis
        df['LapTimeSeconds'] = df['LapTime'].dt.total_seconds()
        
        # Remove outliers (laps that are too slow or too fast)
        if len(df) > 0:
            q1 = df['LapTimeSeconds'].quantile(0.05)
            q3 = df['LapTimeSeconds'].quantile(0.95)
            df = df[(df['LapTimeSeconds'] >= q1) & (df['LapTimeSeconds'] <= q3)]
        
        return df
    
    def calculate_compound_performance(self, laps_data: pd.DataFrame) -> Dict:
        """Calculate performance metrics for each tyre compound"""
        if laps_data.empty or 'Compound' not in laps_data.columns:
            return {}
        
        compounds = {}
        for compound in laps_data['Compound'].unique():
            compound_laps = laps_data[laps_data['Compound'] == compound]
            if len(compound_laps) > 0:
                compounds[compound] = {
                    'average_lap_time': compound_laps['LapTimeSeconds'].mean(),
                    'best_lap_time': compound_laps['LapTimeSeconds'].min(),
                    'consistency': compound_laps['LapTimeSeconds'].std(),
                    'laps_analyzed': len(compound_laps)
                }
        
        return compounds
    
    def calculate_driver_consistency(self, laps_data: pd.DataFrame) -> pd.DataFrame:
        """Calculate consistency metrics for each driver"""
        if laps_data.empty:
            return pd.DataFrame()
        
        consistency_data = []
        for driver in laps_data['Driver'].unique():
            driver_laps = laps_data[laps_data['Driver'] == driver]
            if len(driver_laps) > 1:
                consistency_data.append({
                    'Driver': driver,
                    'AverageLapTime': driver_laps['LapTimeSeconds'].mean(),
                    'StdDev': driver_laps['LapTimeSeconds'].std(),
                    'ConsistencyScore': 1 / driver_laps['LapTimeSeconds'].std() if driver_laps['LapTimeSeconds'].std() > 0 else 0,
                    'LapsCompleted': len(driver_laps),
                    'BestLap': driver_laps['LapTimeSeconds'].min()
                })
        
        return pd.DataFrame(consistency_data).sort_values('ConsistencyScore', ascending=False)
    
    def process_telemetry_data(self, telemetry_data: pd.DataFrame) -> pd.DataFrame:
        """Process and enhance telemetry data"""
        if telemetry_data.empty:
            return telemetry_data
        
        df = telemetry_data.copy()
        
        # Calculate acceleration from speed
        if 'Speed' in df.columns:
            df['Acceleration'] = df['Speed'].diff() / df['Time'].diff().dt.total_seconds()
            df['Acceleration'] = df['Acceleration'].fillna(0)
        
        # Calculate cornering forces (simplified)
        if all(col in df.columns for col in ['Speed', 'X', 'Y']):
            df['LateralG'] = (df['Speed'] * df['Speed'].diff()) / 9.81
            df['LateralG'] = df['LateralG'].fillna(0)
        
        return df
    
    def get_team_color(self, team_name: str) -> str:
        """Get team color for visualizations"""
        return self.team_colors.get(team_name, '#888888')
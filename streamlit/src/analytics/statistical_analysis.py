import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
import logging

logger = logging.getLogger(__name__)

class StatisticalAnalyzer:
    """Performs statistical analysis on F1 data"""
    
    def __init__(self):
        pass
    
    def calculate_correlation_matrix(self, session) -> pd.DataFrame:
        """Calculate correlation matrix for numerical lap data"""
        try:
            laps = session.laps.copy()
            
            # Select numerical columns
            numerical_cols = laps.select_dtypes(include=[np.number]).columns
            correlation_data = laps[numerical_cols].corr()
            
            return correlation_data
            
        except Exception as e:
            logger.error(f"Error calculating correlation matrix: {e}")
            return pd.DataFrame()
    
    def analyze_tyre_performance(self, session) -> Dict:
        """Analyze tyre compound performance"""
        try:
            laps = session.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            if 'Compound' not in clean_laps.columns:
                return {}
            
            tyre_analysis = {}
            for compound in clean_laps['Compound'].unique():
                compound_laps = clean_laps[clean_laps['Compound'] == compound]
                if len(compound_laps) > 0:
                    tyre_analysis[compound] = {
                        'average_lap_time': compound_laps['LapTimeSeconds'].mean(),
                        'best_lap_time': compound_laps['LapTimeSeconds'].min(),
                        'lap_count': len(compound_laps),
                        'std_dev': compound_laps['LapTimeSeconds'].std(),
                        'drivers_used': compound_laps['Driver'].unique().tolist()
                    }
            
            return tyre_analysis
            
        except Exception as e:
            logger.error(f"Error analyzing tyre performance: {e}")
            return {}
    
    def calculate_driver_consistency(self, session) -> pd.DataFrame:
        """Calculate consistency metrics for each driver"""
        try:
            laps = session.laps
            clean_laps = laps[laps['LapTime'].notna()].copy()
            clean_laps['LapTimeSeconds'] = clean_laps['LapTime'].dt.total_seconds()
            
            consistency_data = []
            for driver in clean_laps['Driver'].unique():
                driver_laps = clean_laps[clean_laps['Driver'] == driver]
                if len(driver_laps) > 1:
                    lap_times = driver_laps['LapTimeSeconds']
                    consistency_data.append({
                        'Driver': driver,
                        'AverageLapTime': lap_times.mean(),
                        'StdDev': lap_times.std(),
                        'ConsistencyScore': 1 / lap_times.std() if lap_times.std() > 0 else 0,
                        'BestLap': lap_times.min(),
                        'WorstLap': lap_times.max(),
                        'LapCount': len(lap_times)
                    })
            
            return pd.DataFrame(consistency_data).sort_values('ConsistencyScore', ascending=False)
            
        except Exception as e:
            logger.error(f"Error calculating driver consistency: {e}")
            return pd.DataFrame()
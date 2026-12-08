import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
import logging

logger = logging.getLogger(__name__)

class RaceStrategySimulator:
    """Simulates complete race strategies"""
    
    def __init__(self):
        self.pit_stop_time = 20.0  # seconds
        self.tyre_compounds = ['SOFT', 'MEDIUM', 'HARD']
        
    def simulate_race(self, drivers: List[Dict], total_laps: int, 
                     track: str, weather: str = 'DRY') -> pd.DataFrame:
        """Simulate a complete race with multiple drivers"""
        race_data = []
        
        for driver_info in drivers:
            driver_result = self._simulate_driver_race(
                driver_info, total_laps, track, weather
            )
            race_data.append(driver_result)
        
        # Sort by finishing position
        race_df = pd.DataFrame(race_data)
        race_df = race_df.sort_values('TotalTime')
        race_df['Position'] = range(1, len(race_df) + 1)
        
        return race_df
    
    def _simulate_driver_race(self, driver: Dict, total_laps: int, 
                            track: str, weather: str) -> Dict:
        """Simulate race for a single driver"""
        try:
            # Determine strategy
            strategy = self._determine_strategy(driver, total_laps)
            
            total_time = 0
            pit_stops = 0
            current_lap = 0
            stints = []
            
            for stint in strategy['stints']:
                compound, stint_laps = stint
                stint_time = self._simulate_stint(
                    driver, track, compound, stint_laps, current_lap
                )
                
                total_time += stint_time
                current_lap += stint_laps
                stints.append({
                    'compound': compound,
                    'laps': stint_laps,
                    'time': stint_time
                })
                
                # Add pit stop time if not last stint
                if current_lap < total_laps:
                    total_time += self.pit_stop_time
                    pit_stops += 1
            
            return {
                'Driver': driver['name'],
                'Team': driver['team'],
                'Strategy': strategy['name'],
                'TotalTime': total_time,
                'PitStops': pit_stops,
                'AverageLapTime': total_time / total_laps,
                'Stints': stints
            }
            
        except Exception as e:
            logger.error(f"Error simulating driver race: {e}")
            return {
                'Driver': driver['name'],
                'Team': driver['team'],
                'Strategy': 'Error',
                'TotalTime': 0,
                'PitStops': 0,
                'AverageLapTime': 0,
                'Stints': []
            }
    
    def _determine_strategy(self, driver: Dict, total_laps: int) -> Dict:
        """Determine optimal strategy for driver"""
        strategies = {
            'Aggressive': {
                'name': '1-Stop Soft-Medium',
                'stints': [('SOFT', total_laps//2), ('MEDIUM', total_laps - total_laps//2)]
            },
            'Conservative': {
                'name': '1-Stop Medium-Hard', 
                'stints': [('MEDIUM', total_laps//2 + 5), ('HARD', total_laps - total_laps//2 - 5)]
            },
            'TwoStop': {
                'name': '2-Stop Soft-Soft-Medium',
                'stints': [('SOFT', 15), ('SOFT', 15), ('MEDIUM', total_laps - 30)]
            }
        }
        
        # Simple strategy selection based on driver/team
        if driver['team'] in ['Red Bull', 'Ferrari']:
            return strategies['Aggressive']
        elif driver['team'] in ['Mercedes', 'McLaren']:
            return strategies['Conservative']
        else:
            return np.random.choice(list(strategies.values()))
    
    def _simulate_stint(self, driver: Dict, track: str, compound: str, 
                       laps: int, start_lap: int) -> float:
        """Simulate a stint with given compound"""
        base_lap_time = self._get_base_lap_time(track, driver)
        compound_modifier = self._get_compound_modifier(compound)
        
        total_time = 0
        for lap in range(laps):
            lap_time = base_lap_time * compound_modifier
            
            # Fuel effect (decreases over stint)
            fuel_effect = (laps - lap) * 0.03
            lap_time += fuel_effect
            
            # Tyre degradation
            degradation = lap * 0.05 * self._get_degradation_rate(compound)
            lap_time += degradation
            
            total_time += lap_time
        
        return total_time
    
    def _get_base_lap_time(self, track: str, driver: Dict) -> float:
        """Get base lap time for track and driver"""
        track_times = {
            'Monza': 85.0, 'Monaco': 75.0, 'Silverstone': 88.0,
            'Spa': 105.0, 'Suzuka': 95.0, 'Default': 90.0
        }
        
        base_time = track_times.get(track, track_times['Default'])
        
        # Adjust for driver skill and team performance
        driver_skill = driver.get('skill', 0.8)
        team_performance = driver.get('team_performance', 0.8)
        
        performance_factor = (driver_skill + team_performance) / 2
        
        return base_time / performance_factor
    
    def _get_compound_modifier(self, compound: str) -> float:
        """Get performance modifier for tyre compound"""
        modifiers = {
            'SOFT': 0.98,   # Soft tyres are faster
            'MEDIUM': 1.0,  # Medium is baseline
            'HARD': 1.02    # Hard tyres are slower
        }
        return modifiers.get(compound, 1.0)
    
    def _get_degradation_rate(self, compound: str) -> float:
        """Get degradation rate for tyre compound"""
        rates = {
            'SOFT': 1.2,    # Soft tyres degrade faster
            'MEDIUM': 1.0,  # Medium degradation
            'HARD': 0.8     # Hard tyres degrade slower
        }
        return rates.get(compound, 1.0)
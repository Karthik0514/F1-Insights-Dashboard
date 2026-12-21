import numpy as np
import pandas as pd
from typing import Dict, List, Tuple
import logging

logger = logging.getLogger(__name__)

class LapSimulator:
    """Simulates lap times based on car performance and conditions"""
    
    def __init__(self):
        self.car_performance = {
            'Red Bull': {'power': 1.0, 'aero': 1.0, 'reliability': 0.95},
            'Ferrari': {'power': 0.98, 'aero': 0.99, 'reliability': 0.92},
            'Mercedes': {'power': 0.97, 'aero': 0.98, 'reliability': 0.94},
            'McLaren': {'power': 0.96, 'aero': 0.97, 'reliability': 0.90},
            'Aston Martin': {'power': 0.95, 'aero': 0.96, 'reliability': 0.88}
        }
        
        self.driver_skill = {
            'VER': 1.0, 'HAM': 0.98, 'LEC': 0.96, 'NOR': 0.94, 'PER': 0.92,
            'SAI': 0.93, 'RUS': 0.91, 'ALO': 0.95, 'PIA': 0.89, 'STR': 0.87
        }
    
    def simulate_lap(self, driver: str, team: str, track: str, 
                    fuel_load: float, tyre_compound: str, tyre_age: int) -> Dict:
        """Simulate a single lap time"""
        try:
            # Base lap time for track (in seconds)
            track_base_times = {
                'Monza': 85.0, 'Monaco': 75.0, 'Silverstone': 88.0,
                'Spa': 105.0, 'Suzuka': 95.0, 'Default': 90.0
            }
            
            base_time = track_base_times.get(track, track_base_times['Default'])
            
            # Apply car performance modifiers
            car_mod = self.car_performance.get(team, {'power': 0.9, 'aero': 0.9, 'reliability': 0.8})
            car_performance = (car_mod['power'] + car_mod['aero']) / 2
            
            # Apply driver skill
            driver_skill = self.driver_skill.get(driver, 0.8)
            
            # Fuel effect (approx 0.03s per kg)
            fuel_effect = fuel_load * 0.03
            
            # Tyre effects
            tyre_effects = self._calculate_tyre_effect(tyre_compound, tyre_age)
            
            # Calculate final lap time
            performance_factor = (car_performance + driver_skill) / 2
            lap_time = base_time / performance_factor + fuel_effect + tyre_effects
            
            # Add some random variation
            random_variation = np.random.normal(0, 0.1)  # 0.1 seconds variation
            lap_time += random_variation
            
            return {
                'lap_time': lap_time,
                'base_time': base_time,
                'car_performance_effect': (1 - car_performance) * base_time,
                'driver_skill_effect': (1 - driver_skill) * base_time,
                'fuel_effect': fuel_effect,
                'tyre_effect': tyre_effects,
                'random_variation': random_variation
            }
            
        except Exception as e:
            logger.error(f"Error simulating lap: {e}")
            return {'lap_time': 0, 'error': str(e)}
    
    def simulate_race_pace(self, driver: str, team: str, track: str, 
                          total_laps: int, starting_fuel: float) -> pd.DataFrame:
        """Simulate race pace with fuel burn and tyre degradation"""
        lap_data = []
        current_fuel = starting_fuel
        tyre_age = 0
        
        for lap in range(1, total_laps + 1):
            lap_result = self.simulate_lap(
                driver, team, track, current_fuel, 'MEDIUM', tyre_age
            )
            
            lap_data.append({
                'Lap': lap,
                'LapTime': lap_result['lap_time'],
                'FuelLoad': current_fuel,
                'TyreAge': tyre_age,
                'FuelEffect': lap_result['fuel_effect'],
                'TyreEffect': lap_result['tyre_effect']
            })
            
            # Fuel burns at approx 2kg per lap
            current_fuel = max(0, current_fuel - 2.0)
            tyre_age += 1
        
        return pd.DataFrame(lap_data)
    
    def _calculate_tyre_effect(self, compound: str, age: int) -> float:
        """Calculate tyre degradation effect on lap time"""
        degradation_rates = {
            'SOFT': 0.08,   # 0.08s per lap degradation
            'MEDIUM': 0.05, # 0.05s per lap degradation  
            'HARD': 0.03    # 0.03s per lap degradation
        }
        
        base_rate = degradation_rates.get(compound, 0.05)
        
        # Tyre degradation is non-linear - increases with age
        if age < 5:
            effective_rate = base_rate * 0.5  # New tyres are faster
        elif age < 15:
            effective_rate = base_rate
        else:
            effective_rate = base_rate * 1.5  # Old tyres degrade faster
        
        return age * effective_rate
    
    def compare_drivers_pace(self, drivers: List[str], teams: List[str], 
                           track: str, laps: int) -> pd.DataFrame:
        """Compare race pace between multiple drivers"""
        comparison_data = []
        
        for driver, team in zip(drivers, teams):
            race_pace = self.simulate_race_pace(driver, team, track, laps, 110)
            avg_pace = race_pace['LapTime'].mean()
            best_lap = race_pace['LapTime'].min()
            consistency = race_pace['LapTime'].std()
            
            comparison_data.append({
                'Driver': driver,
                'Team': team,
                'AverageLapTime': avg_pace,
                'BestLapTime': best_lap,
                'Consistency': consistency,
                'TotalRaceTime': race_pace['LapTime'].sum()
            })
        
        return pd.DataFrame(comparison_data).sort_values('TotalRaceTime')
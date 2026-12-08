import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional
import pulp
import logging

logger = logging.getLogger(__name__)

class StrategyOptimizer:
    """Optimizes race strategies including pit stops and tyre choices"""
    
    def __init__(self):
        self.tyre_compounds = ['SOFT', 'MEDIUM', 'HARD']
        self.tyre_performance = {
            'SOFT': {'pace': 1.0, 'degradation': 0.15, 'lifespan': 20},
            'MEDIUM': {'pace': 1.02, 'degradation': 0.10, 'lifespan': 30},
            'HARD': {'pace': 1.05, 'degradation': 0.07, 'lifespan': 40}
        }
    
    def optimize_pit_strategy(self, race_laps: int, compound_data: Dict) -> Dict:
        """Optimize pit stop strategy for a race"""
        try:
            # Create optimization problem
            prob = pulp.LpProblem("F1_Strategy_Optimization", pulp.LpMinimize)
            
            # Decision variables: stint lengths for each possible compound
            stint_vars = {}
            for compound in self.tyre_compounds:
                stint_vars[compound] = pulp.LpVariable(
                    f"stint_{compound}", lowBound=0, upBound=race_laps, cat='Integer'
                )
            
            # Constraints: total laps must equal race laps
            prob += pulp.lpSum(stint_vars.values()) == race_laps
            
            # Constraints: stint length must be within tyre lifespan
            for compound in self.tyre_compounds:
                max_laps = self.tyre_performance[compound]['lifespan']
                prob += stint_vars[compound] <= max_laps
            
            # Objective: minimize total race time
            # This is a simplified model - in reality, we'd consider compound performance
            total_time = pulp.lpSum([
                stint_vars[compound] * self.tyre_performance[compound]['pace']
                for compound in self.tyre_compounds
            ])
            
            prob += total_time
            
            # Solve
            prob.solve(pulp.PULP_CBC_CMD(msg=0))
            
            # Extract solution
            solution = {}
            total_stints = 0
            for compound in self.tyre_compounds:
                laps = int(stint_vars[compound].value())
                if laps > 0:
                    solution[compound] = laps
                    total_stints += 1
            
            strategy = {
                'optimal_stints': solution,
                'total_pit_stops': total_stints - 1,
                'status': pulp.LpStatus[prob.status],
                'estimated_race_time': pulp.value(total_time)
            }
            
            return strategy
            
        except Exception as e:
            logger.error(f"Error optimizing pit strategy: {e}")
            return {}
    
    def simulate_race_strategy(self, base_lap_time: float, race_laps: int, 
                             starting_compound: str) -> pd.DataFrame:
        """Simulate race with different strategies"""
        strategies = []
        
        # Define possible strategies
        strategy_options = [
            {'name': '1-Stop Soft-Medium', 'stints': [('SOFT', race_laps//2), ('MEDIUM', race_laps//2)]},
            {'name': '1-Stop Medium-Hard', 'stints': [('MEDIUM', race_laps//2 + 5), ('HARD', race_laps//2 - 5)]},
            {'name': '2-Stop Soft-Soft-Medium', 'stints': [('SOFT', 15), ('SOFT', 15), ('MEDIUM', race_laps-30)]},
            {'name': '2-Stop Soft-Medium-Hard', 'stints': [('SOFT', 15), ('MEDIUM', 20), ('HARD', race_laps-35)]}
        ]
        
        for strategy in strategy_options:
            total_time = 0
            pit_stop_time = 0
            current_lap = 0
            
            for stint in strategy['stints']:
                compound, stint_laps = stint
                stint_time = self._calculate_stint_time(base_lap_time, compound, stint_laps)
                total_time += stint_time
                current_lap += stint_laps
                
                # Add pit stop time (except for first stint)
                if current_lap < race_laps:
                    total_time += 20  # 20 seconds for pit stop
                    pit_stop_time += 20
            
            strategies.append({
                'Strategy': strategy['name'],
                'TotalTime': total_time,
                'PitStops': len(strategy['stints']) - 1,
                'PitStopTime': pit_stop_time,
                'FinalLap': current_lap
            })
        
        return pd.DataFrame(strategies).sort_values('TotalTime')
    
    def _calculate_stint_time(self, base_lap_time: float, compound: str, laps: int) -> float:
        """Calculate total time for a stint considering tyre degradation"""
        degradation_rate = self.tyre_performance[compound]['degradation']
        compound_pace = self.tyre_performance[compound]['pace']
        
        total_time = 0
        for lap in range(laps):
            # Lap time increases with tyre degradation
            lap_time = base_lap_time * compound_pace * (1 + degradation_rate * lap / 10)
            total_time += lap_time
        
        return total_time
    
    def optimize_fantasy_team(self, driver_data: pd.DataFrame, budget: float = 100.0) -> Dict:
        """Optimize fantasy team selection under budget constraints"""
        try:
            prob = pulp.LpProblem("Fantasy_Team_Optimization", pulp.LpMaximize)
            
            # Decision variables: select driver or not
            driver_vars = {}
            for _, driver in driver_data.iterrows():
                driver_vars[driver['Driver']] = pulp.LpVariable(
                    f"driver_{driver['Driver']}", cat='Binary'
                )
            
            # Constraint: budget
            prob += pulp.lpSum([
                driver_vars[driver['Driver']] * driver['Cost'] 
                for _, driver in driver_data.iterrows()
            ]) <= budget
            
            # Constraint: select exactly 5 drivers
            prob += pulp.lpSum(driver_vars.values()) == 5
            
            # Objective: maximize expected points
            prob += pulp.lpSum([
                driver_vars[driver['Driver']] * driver['ExpectedPoints'] 
                for _, driver in driver_data.iterrows()
            ])
            
            # Solve
            prob.solve(pulp.PULP_CBC_CMD(msg=0))
            
            # Extract solution
            selected_drivers = []
            total_cost = 0
            total_points = 0
            
            for _, driver in driver_data.iterrows():
                if pulp.value(driver_vars[driver['Driver']]) == 1:
                    selected_drivers.append(driver['Driver'])
                    total_cost += driver['Cost']
                    total_points += driver['ExpectedPoints']
            
            return {
                'selected_drivers': selected_drivers,
                'total_cost': total_cost,
                'total_points': total_points,
                'budget_remaining': budget - total_cost,
                'status': pulp.LpStatus[prob.status]
            }
            
        except Exception as e:
            logger.error(f"Error optimizing fantasy team: {e}")
            return {}
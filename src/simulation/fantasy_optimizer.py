import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import pulp
import logging

logger = logging.getLogger(__name__)

class FantasyTeamOptimizer:
    """Optimizes F1 fantasy team selection"""
    
    def __init__(self, budget: float = 100.0):
        self.budget = budget
        self.driver_costs = {}
        self.constructor_costs = {}
    
    def load_driver_data(self, driver_data: pd.DataFrame):
        """Load driver data with costs and expected points"""
        self.driver_data = driver_data
    
    def load_constructor_data(self, constructor_data: pd.DataFrame):
        """Load constructor data with costs and expected points"""
        self.constructor_data = constructor_data
    
    def optimize_team(self) -> Dict:
        """Optimize fantasy team selection"""
        try:
            # Create optimization problem
            prob = pulp.LpProblem("F1_Fantasy_Team", pulp.LpMaximize)
            
            # Driver selection variables
            driver_vars = pulp.LpVariable.dicts(
                "Driver", 
                self.driver_data['Driver'].tolist(),
                cat='Binary'
            )
            
            # Constructor selection variable (select one)
            constructor_vars = pulp.LpVariable.dicts(
                "Constructor",
                self.constructor_data['Constructor'].tolist(),
                cat='Binary'
            )
            
            # Constraints
            # Select exactly 5 drivers
            prob += pulp.lpSum([driver_vars[d] for d in self.driver_data['Driver']]) == 5
            
            # Select exactly 1 constructor
            prob += pulp.lpSum([constructor_vars[c] for c in self.constructor_data['Constructor']]) == 1
            
            # Budget constraint
            prob += (pulp.lpSum([
                driver_vars[d] * self.driver_data[self.driver_data['Driver'] == d]['Cost'].iloc[0] 
                for d in self.driver_data['Driver']
            ]) + pulp.lpSum([
                constructor_vars[c] * self.constructor_data[self.constructor_data['Constructor'] == c]['Cost'].iloc[0]
                for c in self.constructor_data['Constructor']
            ])) <= self.budget
            
            # Objective: maximize expected points
            prob += pulp.lpSum([
                driver_vars[d] * self.driver_data[self.driver_data['Driver'] == d]['ExpectedPoints'].iloc[0]
                for d in self.driver_data['Driver']
            ]) + pulp.lpSum([
                constructor_vars[c] * self.constructor_data[self.constructor_data['Constructor'] == c]['ExpectedPoints'].iloc[0]
                for c in self.constructor_data['Constructor']
            ])
            
            # Solve
            prob.solve(pulp.PULP_CBC_CMD(msg=0))
            
            # Extract solution
            selected_drivers = []
            selected_constructor = None
            total_cost = 0
            total_points = 0
            
            for driver in self.driver_data['Driver']:
                if pulp.value(driver_vars[driver]) == 1:
                    cost = self.driver_data[self.driver_data['Driver'] == driver]['Cost'].iloc[0]
                    points = self.driver_data[self.driver_data['Driver'] == driver]['ExpectedPoints'].iloc[0]
                    selected_drivers.append({
                        'driver': driver,
                        'cost': cost,
                        'expected_points': points
                    })
                    total_cost += cost
                    total_points += points
            
            for constructor in self.constructor_data['Constructor']:
                if pulp.value(constructor_vars[constructor]) == 1:
                    cost = self.constructor_data[self.constructor_data['Constructor'] == constructor]['Cost'].iloc[0]
                    points = self.constructor_data[self.constructor_data['Constructor'] == constructor]['ExpectedPoints'].iloc[0]
                    selected_constructor = {
                        'constructor': constructor,
                        'cost': cost,
                        'expected_points': points
                    }
                    total_cost += cost
                    total_points += points
            
            return {
                'selected_drivers': selected_drivers,
                'selected_constructor': selected_constructor,
                'total_cost': total_cost,
                'total_points': total_points,
                'budget_remaining': self.budget - total_cost,
                'status': pulp.LpStatus[prob.status]
            }
            
        except Exception as e:
            logger.error(f"Error optimizing fantasy team: {e}")
            return {}
    
    def generate_sample_data(self) -> tuple:
        """Generate sample driver and constructor data"""
        drivers = [
            {'Driver': 'VER', 'Cost': 30.5, 'ExpectedPoints': 25.0},
            {'Driver': 'HAM', 'Cost': 28.0, 'ExpectedPoints': 22.0},
            {'Driver': 'LEC', 'Cost': 26.5, 'ExpectedPoints': 20.0},
            {'Driver': 'NOR', 'Cost': 25.0, 'ExpectedPoints': 18.0},
            {'Driver': 'PER', 'Cost': 24.5, 'ExpectedPoints': 17.0},
            {'Driver': 'SAI', 'Cost': 24.0, 'ExpectedPoints': 16.0},
            {'Driver': 'RUS', 'Cost': 23.5, 'ExpectedPoints': 15.0},
            {'Driver': 'ALO', 'Cost': 23.0, 'ExpectedPoints': 14.0},
            {'Driver': 'PIA', 'Cost': 22.5, 'ExpectedPoints': 13.0},
            {'Driver': 'STR', 'Cost': 22.0, 'ExpectedPoints': 12.0}
        ]
        
        constructors = [
            {'Constructor': 'Red Bull', 'Cost': 28.0, 'ExpectedPoints': 22.0},
            {'Constructor': 'Mercedes', 'Cost': 25.0, 'ExpectedPoints': 19.0},
            {'Constructor': 'Ferrari', 'Cost': 24.0, 'ExpectedPoints': 18.0},
            {'Constructor': 'McLaren', 'Cost': 22.0, 'ExpectedPoints': 16.0},
            {'Constructor': 'Aston Martin', 'Cost': 20.0, 'ExpectedPoints': 14.0}
        ]
        
        return pd.DataFrame(drivers), pd.DataFrame(constors)
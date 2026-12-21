import fastf1
import requests
import pandas as pd
from typing import Dict, List, Optional
from pathlib import Path
from .cache_manager import CacheManager

class F1DataCollector:
    """Handles data collection from FastF1 and Ergast API"""
    
    def __init__(self, cache_dir: str = "./data/cache"):
        # Resolve relative cache paths from the project root, not the shell CWD.
        project_root = Path(__file__).resolve().parents[2]
        cache_path = Path(cache_dir)
        if not cache_path.is_absolute():
            cache_path = project_root / cache_path
        cache_path.mkdir(parents=True, exist_ok=True)
        self.cache_dir = str(cache_path)
        fastf1.Cache.enable_cache(self.cache_dir)
        self.cache_manager = CacheManager(cache_dir=self.cache_dir)
    
    def get_race_schedule(self, year: int) -> pd.DataFrame:
        """Fetch race schedule for a given year"""
        cache_key = f"schedule_{year}"
        cached_data = self.cache_manager.get(cache_key)
        
        if cached_data is not None:
            return cached_data
        
        try:
            schedule = fastf1.get_event_schedule(year)
            self.cache_manager.set(cache_key, schedule)
            return schedule
        except Exception as e:
            # Fallback to Ergast API
            return self._get_schedule_ergast(year)
    
    def get_session_data(self, year: int, event: str, session: str) -> fastf1.core.Session:
        """Load session data"""
        cache_key = f"session_{year}_{event}_{session}"
        cached_data = self.cache_manager.get(cache_key)
        
        if cached_data is not None:
            return cached_data
        
        session_data = fastf1.get_session(year, event, session)
        session_data.load()
        self.cache_manager.set(cache_key, session_data)
        return session_data
    
    def get_driver_telemetry(self, session, driver: str) -> pd.DataFrame:
        """Get telemetry data for specific driver"""
        lap = session.laps.pick_driver(driver).pick_fastest()
        telemetry = lap.get_telemetry()
        return telemetry
    
    def _get_schedule_ergast(self, year: int) -> pd.DataFrame:
        """Fallback to Ergast API for schedule data"""
        url = f"http://ergast.com/api/f1/{year}.json"
        response = requests.get(url)
        data = response.json()
        
        races = data['MRData']['RaceTable']['Races']
        schedule_data = []
        
        for race in races:
            schedule_data.append({
                'RoundNumber': race['round'],
                'EventName': race['raceName'],
                'EventDate': race['date'],
                'Circuit': race['Circuit']['circuitName'],
                'Location': f"{race['Circuit']['Location']['locality']}, {race['Circuit']['Location']['country']}"
            })
        
        return pd.DataFrame(schedule_data)
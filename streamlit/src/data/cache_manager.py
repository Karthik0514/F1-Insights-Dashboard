import pickle
import os
from datetime import datetime, timedelta
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

class CacheManager:
    """Manages data caching to reduce API calls"""
    
    def __init__(self, cache_dir: str = "./data/cache", expiry_hours: int = 24):
        self.cache_dir = cache_dir
        self.expiry_hours = expiry_hours
        os.makedirs(cache_dir, exist_ok=True)
    
    def _get_cache_path(self, key: str) -> str:
        """Get file path for cache key"""
        safe_key = "".join(c for c in key if c.isalnum() or c in ('-', '_')).rstrip()
        return os.path.join(self.cache_dir, f"{safe_key}.pkl")
    
    def get(self, key: str) -> Optional[Any]:
        """Retrieve data from cache"""
        cache_path = self._get_cache_path(key)
        
        if not os.path.exists(cache_path):
            return None
        
        try:
            # Check if cache is expired
            file_time = datetime.fromtimestamp(os.path.getmtime(cache_path))
            if datetime.now() - file_time > timedelta(hours=self.expiry_hours):
                os.remove(cache_path)
                return None
            
            with open(cache_path, 'rb') as f:
                data = pickle.load(f)
            logger.debug(f"Cache hit for key: {key}")
            return data
        except Exception as e:
            logger.warning(f"Error reading cache for {key}: {e}")
            return None
    
    def set(self, key: str, data: Any) -> bool:
        """Store data in cache"""
        try:
            cache_path = self._get_cache_path(key)
            with open(cache_path, 'wb') as f:
                pickle.dump(data, f)
            logger.debug(f"Cache set for key: {key}")
            return True
        except Exception as e:
            logger.warning(f"Error setting cache for {key}: {e}")
            return False
    
    def clear(self, key: str = None) -> bool:
        """Clear cache for specific key or all cache"""
        try:
            if key:
                cache_path = self._get_cache_path(key)
                if os.path.exists(cache_path):
                    os.remove(cache_path)
            else:
                for file in os.listdir(self.cache_dir):
                    if file.endswith('.pkl'):
                        os.remove(os.path.join(self.cache_dir, file))
            return True
        except Exception as e:
            logger.error(f"Error clearing cache: {e}")
            return False
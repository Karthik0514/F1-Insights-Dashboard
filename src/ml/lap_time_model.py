import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, LabelEncoder
from sklearn.metrics import mean_absolute_error, r2_score
import joblib
import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

class LapTimePredictor:
    """Predicts lap times based on various factors"""
    
    def __init__(self):
        self.model = None
        self.scaler = StandardScaler()
        self.label_encoders = {}
        self.feature_columns = []
        self.is_trained = False
    
    def prepare_training_data(self, laps_data: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        """Prepare lap data for training"""
        try:
            data = laps_data.copy()
            
            # Feature engineering
            data['LapTimeSeconds'] = data['LapTime'].dt.total_seconds()
            data['LapNumber'] = pd.to_numeric(data['LapNumber'], errors='coerce')
            data['Stint'] = pd.to_numeric(data['Stint'], errors='coerce')
            
            # Calculate tyre age
            data['TyreAge'] = data.groupby(['Driver', 'Stint'])['LapNumber'].transform(
                lambda x: x - x.min()
            )
            
            # Select features
            categorical_features = ['Driver', 'Team', 'Compound', 'TrackStatus']
            numerical_features = ['LapNumber', 'Stint', 'TyreAge', 'TrackTemp', 'AirTemp']
            
            # Encode categorical features
            for col in categorical_features:
                if col in data.columns:
                    self.label_encoders[col] = LabelEncoder()
                    data[col] = self.label_encoders[col].fit_transform(data[col].astype(str))
            
            self.feature_columns = categorical_features + numerical_features
            self.feature_columns = [col for col in self.feature_columns if col in data.columns]
            
            X = data[self.feature_columns].fillna(0)
            y = data['LapTimeSeconds']
            
            # Remove outliers
            Q1 = y.quantile(0.05)
            Q3 = y.quantile(0.95)
            mask = (y >= Q1) & (y <= Q3)
            X = X[mask]
            y = y[mask]
            
            X_scaled = self.scaler.fit_transform(X)
            
            return X_scaled, y
            
        except Exception as e:
            logger.error(f"Error preparing lap time data: {e}")
            raise
    
    def train(self, laps_data: pd.DataFrame) -> Dict:
        """Train the lap time prediction model"""
        try:
            X, y = self.prepare_training_data(laps_data)
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42
            )
            
            self.model = RandomForestRegressor(
                n_estimators=100,
                max_depth=10,
                random_state=42,
                n_jobs=-1
            )
            
            self.model.fit(X_train, y_train)
            
            # Evaluate model
            y_pred = self.model.predict(X_test)
            mae = mean_absolute_error(y_test, y_pred)
            r2 = r2_score(y_test, y_pred)
            
            self.is_trained = True
            
            results = {
                'mae': mae,
                'r2_score': r2,
                'feature_importance': dict(zip(self.feature_columns, self.model.feature_importances_))
            }
            
            logger.info(f"Lap time model trained - MAE: {mae:.3f}s, R²: {r2:.3f}")
            return results
            
        except Exception as e:
            logger.error(f"Error training lap time model: {e}")
            raise
    
    def predict_lap_times(self, conditions: pd.DataFrame) -> pd.DataFrame:
        """Predict lap times for given conditions"""
        if not self.is_trained:
            raise ValueError("Model must be trained before prediction")
        
        try:
            X = conditions[self.feature_columns].copy()
            
            # Encode categorical variables
            for col, encoder in self.label_encoders.items():
                if col in X.columns:
                    X[col] = X[col].apply(
                        lambda x: x if str(x) in encoder.classes_ else 'unknown'
                    )
                    if 'unknown' not in encoder.classes_:
                        encoder.classes_ = np.append(encoder.classes_, 'unknown')
                    X[col] = encoder.transform(X[col].astype(str))
            
            X = X.fillna(0)
            X_scaled = self.scaler.transform(X)
            
            predictions = self.model.predict(X_scaled)
            
            results = conditions.copy()
            results['PredictedLapTime'] = predictions
            results['PredictedLapTimeSeconds'] = predictions
            
            return results
            
        except Exception as e:
            logger.error(f"Error predicting lap times: {e}")
            raise
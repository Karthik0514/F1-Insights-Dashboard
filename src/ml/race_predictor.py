import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.metrics import accuracy_score, classification_report
import joblib

class RacePredictor:
    """ML model to predict race outcomes"""
    
    def __init__(self):
        self.model = None
        self.scaler = StandardScaler()
        self.label_encoders = {}
        self.feature_columns = []
    
    def prepare_training_data(self, historical_data: pd.DataFrame) -> tuple:
        """Prepare data for training"""
        # Feature engineering
        data = historical_data.copy()
        
        # Encode categorical variables
        categorical_columns = ['Driver', 'Constructor', 'Circuit', 'Weather']
        for col in categorical_columns:
            if col in data.columns:
                self.label_encoders[col] = LabelEncoder()
                data[col] = self.label_encoders[col].fit_transform(data[col].astype(str))
        
        # Select features and target
        feature_columns = ['GridPosition', 'Constructor', 'Circuit', 'Weather', 
                          'TrackTemp', 'AirTemp', 'Humidity']
        
        self.feature_columns = [col for col in feature_columns if col in data.columns]
        
        X = data[self.feature_columns]
        y = data['Position']  # Target: finishing position
        
        # Scale features
        X_scaled = self.scaler.fit_transform(X)
        
        return X_scaled, y
    
    def train(self, historical_data: pd.DataFrame):
        """Train the prediction model"""
        X, y = self.prepare_training_data(historical_data)
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42
        )
        
        # Use ensemble method
        self.model = GradientBoostingClassifier(
            n_estimators=100,
            max_depth=6,
            learning_rate=0.1,
            random_state=42
        )
        
        self.model.fit(X_train, y_train)
        
        # Evaluate model
        y_pred = self.model.predict(X_test)
        accuracy = accuracy_score(y_test, y_pred)
        
        print(f"Model trained with accuracy: {accuracy:.3f}")
        print(classification_report(y_test, y_pred))
        
        return accuracy
    
    def predict_race_outcome(self, race_data: pd.DataFrame) -> pd.DataFrame:
        """Predict outcomes for a race"""
        if self.model is None:
            raise ValueError("Model must be trained before prediction")
        
        # Prepare input data
        X = race_data[self.feature_columns].copy()
        
        # Encode categorical variables
        for col, encoder in self.label_encoders.items():
            if col in X.columns:
                # Handle unseen labels
                X[col] = X[col].apply(lambda x: x if x in encoder.classes_ else 'unknown')
                if 'unknown' not in encoder.classes_:
                    encoder.classes_ = np.append(encoder.classes_, 'unknown')
                X[col] = encoder.transform(X[col].astype(str))
        
        X_scaled = self.scaler.transform(X)
        
        # Make predictions
        predictions = self.model.predict(X_scaled)
        probabilities = self.model.predict_proba(X_scaled)
        
        # Create results dataframe
        results = race_data.copy()
        results['PredictedPosition'] = predictions
        results['WinProbability'] = probabilities[:, 0]  # Probability of winning
        
        return results.sort_values('PredictedPosition')
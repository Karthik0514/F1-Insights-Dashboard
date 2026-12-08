# 🏎️ F1 Insights Dashboard

A Formula 1 analytics and race intelligence platform built with Python. This project brings together race data collection, telemetry analysis, driver and team performance comparisons, machine learning predictions, and race strategy simulations in an interactive Streamlit dashboard.

## 🚀 Overview

F1 Insights Dashboard is designed to explore Formula 1 racing data and gain insights into driver performance, race strategies, lap times, and team competitiveness.

The application uses FastF1 data, data analytics, machine learning techniques, and interactive visualizations to make Formula 1 data easier to explore and understand.

## ✨ Features

### 1. Telemetry Analysis
- Compare telemetry data between Formula 1 drivers.
- Analyze speed, throttle, braking, and gear usage.
- Examine driver telemetry throughout a lap.
- Calculate sector times and fastest laps.

### 2. Driver & Team Performance Analytics
- Compare driver lap times and race pace.
- Analyze team performance.
- Examine tyre compound performance.
- Calculate driver consistency metrics.
- Generate statistical comparisons and correlation analysis.

### 3. Machine Learning Predictions
- Race outcome prediction using a Gradient Boosting model.
- Lap time prediction using Random Forest regression.
- Feature engineering and preprocessing of racing data.
- Model evaluation using performance metrics.

### 4. Race Strategy Simulation
- Simulate different race strategies.
- Compare tyre compound choices.
- Model tyre degradation and fuel effects.
- Simulate pit stops and race pace.
- Optimize tyre stint allocations using linear programming.

### 5. Interactive Dashboard
- Built using Streamlit.
- Interactive Plotly visualizations.
- Season, Grand Prix, and session selection.
- Driver performance analysis and race reports.

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| Python | Core programming language |
| Streamlit | Interactive web dashboard |
| FastF1 | Formula 1 data and telemetry |
| Pandas | Data processing and manipulation |
| NumPy | Numerical computations |
| Scikit-learn | Machine learning |
| Plotly | Interactive visualizations |
| Matplotlib & Seaborn | Data visualization |
| SciPy | Scientific computing |
| PuLP | Optimization and strategy modeling |
| Requests | API communication |
| PyYAML | Configuration management |

## 📁 Project Structure

```text
F1/
│
├── config/
│   └── config.yaml
│
├── data/
│
├── docs/
│
├── notebooks/
│
├── src/
│   ├── analytics/
│   │   ├── performance_comparator.py
│   │   ├── statistical_analysis.py
│   │   └── telemetry_analyzer.py
│   │
│   ├── data/
│   │   ├── cache_manager.py
│   │   ├── data_collector.py
│   │   └── data_processor.py
│   │
│   ├── ml/
│   │   ├── lap_time_model.py
│   │   ├── race_predictor.py
│   │   └── strategy_optimizer.py
│   │
│   ├── simulation/
│   │   ├── fantasy_optimizer.py
│   │   ├── lap_simulator.py
│   │   └── race_strategy.py
│   │
│   ├── visualization/
│   │   ├── interactive_charts.py
│   │   ├── race_plots.py
│   │   └── telemetry_plots.py
│   │
│   ├── web_app/
│   │   ├── components/
│   │   ├── pages/
│   │   └── app.py
│   │
│   └── main.py
│
├── tests/
├── requirements.txt
├── setup.py
└── README.md
```

## ⚙️ Installation & Setup

### Prerequisites
- Python 3.8 or higher
- Git
- Visual Studio Code (recommended)

### 1. Clone the repository

```bash
git clone https://github.com/YOUR-USERNAME/f1-insights-dashboard.git
```

### 2. Navigate into the project

```bash
cd f1-insights-dashboard
```

### 3. Create a virtual environment

```bash
python -m venv venv
```

Activate it:

**Windows:**
```bash
venv\Scripts\activate
```

**macOS / Linux:**
```bash
source venv/bin/activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Run the dashboard

```bash
streamlit run src/main.py
```

Note: The application entry point may require a small initialization fix before this command works; see the application setup in the source code.

## 📊 Data Sources

- **FastF1:** Formula 1 session data, lap times, telemetry, and event schedules.
- **Ergast API:** Historical Formula 1 race schedule fallback.
- **Custom simulation models:** Simulated lap times, race strategies, and performance scenarios.

The application may require an internet connection to retrieve racing data. FastF1 also uses local caching to reduce repeated downloads.

## 🧠 Project Goals

- Explore and analyze Formula 1 racing data.
- Understand differences in driver and team performance.
- Apply machine learning to motorsport analytics.
- Experiment with tyre strategies and pit stop optimization.
- Build an interactive platform for data-driven racing insights.

## 🔮 Future Improvements

- Expand race outcome prediction and model validation.
- Develop more detailed weather-aware race simulations.
- Add additional interactive telemetry comparisons.
- Improve strategy optimization with more realistic race constraints.
- Expand automated report generation.
- Add comprehensive unit and integration tests.

## ⚠️ Disclaimer

This is an independent Formula 1 analytics and simulation project. Predictions and simulated race results are experimental and should not be interpreted as official Formula 1 results or professional race strategy recommendations.

## 👨‍💻 Author

Developed as a Python-based Formula 1 data analytics and machine learning project.

---

⭐ If you find this project interesting, feel free to star the repository!
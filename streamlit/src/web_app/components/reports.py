import streamlit as st
import pandas as pd
from datetime import datetime

class ReportGenerator:
    """Generate analysis reports"""
    
    def __init__(self):
        pass
    
    def generate_session_report(self, session_data):
        """Generate a session analysis report"""
        report = {
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            'session_info': {},
            'performance_metrics': {},
            'analysis': {}
        }
        
        try:
            # Session information
            if hasattr(session_data, 'event'):
                report['session_info'] = {
                    'event_name': session_data.event.get('EventName', 'Unknown'),
                    'session_name': getattr(session_data, 'name', 'Unknown'),
                    'date': session_data.event.get('EventDate', 'Unknown')
                }
            
            # Performance metrics
            laps = session_data.laps
            if not laps.empty:
                fastest_lap = laps.pick_fastest()
                if not fastest_lap.empty:
                    report['performance_metrics']['fastest_lap'] = {
                        'driver': fastest_lap['Driver'].iloc[0],
                        'time': str(fastest_lap['LapTime'].iloc[0]),
                        'team': fastest_lap['Team'].iloc[0] if 'Team' in fastest_lap else 'Unknown'
                    }
                
                # Basic statistics
                clean_laps = laps[laps['LapTime'].notna()]
                if not clean_laps.empty:
                    report['performance_metrics']['total_laps'] = len(clean_laps)
                    report['performance_metrics']['drivers_participated'] = clean_laps['Driver'].nunique()
            
            return report
            
        except Exception as e:
            st.error(f"Error generating report: {e}")
            return report
    
    def display_report(self, report_data):
        """Display the generated report"""
        st.markdown("### Session Analysis Report")
        
        # Session info
        st.markdown("#### Session Information")
        for key, value in report_data['session_info'].items():
            st.write(f"**{key.replace('_', ' ').title()}:** {value}")
        
        # Performance metrics
        st.markdown("#### Performance Metrics")
        metrics = report_data['performance_metrics']
        if metrics:
            for key, value in metrics.items():
                if isinstance(value, dict):
                    st.write(f"**{key.replace('_', ' ').title()}:**")
                    for sub_key, sub_value in value.items():
                        st.write(f"  {sub_key}: {sub_value}")
                else:
                    st.write(f"**{key.replace('_', ' ').title()}:** {value}")
        
        st.markdown(f"*Report generated at: {report_data['timestamp']}*")
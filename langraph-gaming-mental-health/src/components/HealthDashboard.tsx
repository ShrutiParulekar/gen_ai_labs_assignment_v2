import React, { useEffect, useState } from 'react';
import { getHealthMetrics } from '../services/api';

const HealthDashboard: React.FC = () => {
    const [healthMetrics, setHealthMetrics] = useState<any>(null);
    const [loading, setLoading] = useState<boolean>(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        const fetchData = async () => {
            try {
                const data = await getHealthMetrics();
                setHealthMetrics(data);
            } catch (err) {
                setError('Failed to fetch health metrics');
            } finally {
                setLoading(false);
            }
        };

        fetchData();
    }, []);

    if (loading) {
        return (
            <div className="health-dashboard">
                <div className="loading-spinner">⏳ Loading health metrics...</div>
            </div>
        );
    }

    if (error) {
        return (
            <div className="health-dashboard">
                <div className="error-message">❌ {error}</div>
                <p style={{textAlign: 'center', marginTop: '1rem', color: '#666'}}>Please ensure the backend server is running on port 8000.</p>
            </div>
        );
    }

    return (
        <div className="health-dashboard">
            <h2>❤️ Mental Health Dashboard</h2>
            <p style={{color: '#666', marginBottom: '1.5rem'}}>Track your gaming habits and mental wellness metrics</p>
            {healthMetrics && Array.isArray(healthMetrics) ? (
                <div>
                    <h3>📈 Metrics Overview</h3>
                    <ul>
                        {healthMetrics.map((metric: any, index: number) => (
                            <li key={index}>
                                <strong>{metric.name || 'Metric'}:</strong> {metric.value || 'N/A'}
                            </li>
                        ))}
                    </ul>
                </div>
            ) : (
                <div style={{textAlign: 'center', padding: '3rem', color: '#999'}}>
                    <p>📊 No health metrics available yet</p>
                    <p style={{fontSize: '0.9rem', marginTop: '0.5rem'}}>Metrics will appear here once you interact with the chat agent</p>
                </div>
            )}
        </div>
    );
};

export default HealthDashboard;
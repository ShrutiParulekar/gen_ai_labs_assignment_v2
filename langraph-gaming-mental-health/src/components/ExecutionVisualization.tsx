import React, { useEffect, useState } from 'react';
import { getExecutionData } from '../services/api';

const ExecutionVisualization: React.FC = () => {
    const [executionData, setExecutionData] = useState<any>(null);
    const [loading, setLoading] = useState<boolean>(true);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        const fetchData = async () => {
            try {
                const data = await getExecutionData();
                setExecutionData(data);
            } catch (err) {
                setError('Failed to fetch execution data');
            } finally {
                setLoading(false);
            }
        };

        fetchData();
    }, []);

    if (loading) {
        return (
            <div className="execution-visualization">
                <div className="loading-spinner">⏳ Loading execution data...</div>
            </div>
        );
    }

    if (error) {
        return (
            <div className="execution-visualization">
                <div className="error-message">❌ {error}</div>
                <p style={{textAlign: 'center', marginTop: '1rem', color: '#666'}}>Please ensure the backend server is running on port 8000.</p>
            </div>
        );
    }

    return (
        <div className="execution-visualization">
            <h2>📊 LangGraph Execution Flow</h2>
            <p style={{color: '#666', marginBottom: '1.5rem'}}>View the step-by-step execution of the AI agent's reasoning process</p>
            {executionData ? (
                <div>
                    <pre>{JSON.stringify(executionData, null, 2)}</pre>
                </div>
            ) : (
                <div style={{textAlign: 'center', padding: '3rem', color: '#999'}}>
                    <p>🔄 No execution data available yet</p>
                    <p style={{fontSize: '0.9rem', marginTop: '0.5rem'}}>Send a message in the chat to see the agent's execution flow</p>
                </div>
            )}
        </div>
    );
};

export default ExecutionVisualization;
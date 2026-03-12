export interface ChatMessage {
    id: string;
    sender: 'user' | 'agent';
    content: string;
    timestamp: Date;
}

export interface ExecutionData {
    id: string;
    gameTitle: string;
    mentalHealthScore: number;
    executionTime: number; // in seconds
    date: Date;
}

export interface HealthMetric {
    id: string;
    metricName: string;
    value: number;
    unit: string;
    date: Date;
}

export interface ApiResponse<T> {
    success: boolean;
    data: T;
    message?: string;
}
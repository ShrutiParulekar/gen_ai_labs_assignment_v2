import axios from 'axios';

const API_BASE_URL = 'http://localhost:8000'; // Update with your FastAPI backend URL

export const sendMessageToChatAgent = async (message: string, threadId?: string): Promise<any> => {
    try {
        const response = await axios.post(`${API_BASE_URL}/chat`, { 
            message,
            thread_id: threadId 
        });
        return response.data;
    } catch (error) {
        console.error('Error sending message to chat agent:', error);
        throw error;
    }
};

export const getExecutionData = async (): Promise<any> => {
    try {
        const response = await axios.get(`${API_BASE_URL}/execution`);
        return response.data;
    } catch (error) {
        console.error('Error fetching execution data:', error);
        throw error;
    }
};

export const getHealthMetrics = async (): Promise<any> => {
    try {
        const response = await axios.get(`${API_BASE_URL}/health`);
        return response.data;
    } catch (error) {
        console.error('Error fetching health metrics:', error);
        throw error;
    }
};
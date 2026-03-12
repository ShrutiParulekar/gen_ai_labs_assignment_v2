import React, { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import { sendMessageToChatAgent } from '../services/api';

const ChatInterface: React.FC = () => {
    const [message, setMessage] = useState('');
    const [messages, setMessages] = useState<Array<{text: string, sender: string}>>([]);
    const [loading, setLoading] = useState(false);
    const [threadId, setThreadId] = useState<string | undefined>(undefined);
    
    const handleSendMessage = async () => {
        if (message.trim() && !loading) {
            const userMessage = message;
            setMessage('');
            setLoading(true);
            
            // Add user message
            setMessages(prev => [...prev, {text: userMessage, sender: 'user'}]);
            
            try {
                const response = await sendMessageToChatAgent(userMessage, threadId);
                
                // Store thread_id for maintaining conversation history
                if (response && response.thread_id) {
                    setThreadId(response.thread_id);
                }
                
                // Extract text from response (handle both string and object responses)
                let responseText = 'No response received';
                if (typeof response === 'string') {
                    responseText = response;
                } else if (response && response.message) {
                    responseText = response.message;
                } else if (response && response.response) {
                    responseText = response.response;
                } else if (response) {
                    responseText = JSON.stringify(response);
                }
                
                setMessages(prev => [...prev, {text: responseText, sender: 'agent'}]);
            } catch (error) {
                console.error('Chat error:', error);
                setMessages(prev => [...prev, {
                    text: 'Sorry, I\'m having trouble connecting to the server. Please make sure the backend is running on http://localhost:8000', 
                    sender: 'agent'
                }]);
            } finally {
                setLoading(false);
            }
        }
    };

    useEffect(() => {
        const chatContainer = document.getElementById('chat-container');
        if (chatContainer) {
            chatContainer.scrollTop = chatContainer.scrollHeight;
        }
    }, [messages]);

    return (
        <div className="chat-interface">
            <div className="chat-header">
                <h2>💬 Mental Health Support Chat</h2>
                <p>Talk to our AI assistant about gaming and mental wellness</p>
                {threadId && (
                    <div style={{fontSize: '0.8rem', color: '#667eea', marginTop: '0.3rem'}}>
                        ✓ Conversation history active
                    </div>
                )}
            </div>
            <div id="chat-container" className="chat-container">
                {messages.length === 0 && (
                    <div style={{textAlign: 'center', color: '#999', padding: '2rem'}}>
                        <p>👋 Welcome! How can I help you today?</p>
                        <p style={{fontSize: '0.9rem', marginTop: '0.5rem'}}>Try asking about gaming habits, stress management, or mental wellness tips.</p>
                    </div>
                )}
                {messages.map((msg, index) => (
                    <div key={index} className="chat-message">
                        <strong>{msg.sender === 'user' ? 'You' : '🤖 AI Assistant'}:</strong>
                        {msg.sender === 'agent' ? (
                            <ReactMarkdown>{msg.text}</ReactMarkdown>
                        ) : (
                            <span> {msg.text}</span>
                        )}
                    </div>
                ))}
                {loading && (
                    <div className="chat-message" style={{background: 'white', borderLeft: '3px solid #667eea'}}>
                        <em>AI is typing...</em>
                    </div>
                )}
            </div>
            <div className="chat-input-container">
                <input
                    type="text"
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    onKeyPress={(e) => e.key === 'Enter' && handleSendMessage()}
                    placeholder="Type your message here..."
                    disabled={loading}
                />
                <button onClick={handleSendMessage} disabled={loading}>
                    {loading ? '⏳ Sending...' : '📤 Send'}
                </button>
            </div>
        </div>
    );
};

export default ChatInterface;
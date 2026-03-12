import React from 'react';
import ChatInterface from './components/ChatInterface';
import './styles/App.css';

const App: React.FC = () => {
  return (
    <div className="App">
      <nav className="navbar">
        <div className="nav-container">
          <div className="nav-brand">
            <span className="brand-icon">🎮</span>
            <h1>Gaming & Mental Health</h1>
          </div>
        </div>
      </nav>
      <main className="main-content">
        <ChatInterface />
      </main>
      <footer className="footer">
        <p>Powered by LangGraph AI • Supporting Gamers' Mental Wellness</p>
      </footer>
    </div>
  );
};

export default App;
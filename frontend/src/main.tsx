import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { TelegramMiniApp } from './components/TelegramMiniApp';
import './index.css';

// Инициализация Telegram Mini App SDK
const tgWebApp = (
  window as unknown as {
    Telegram?: { WebApp?: { ready?: () => void; expand?: () => void; initData?: string } };
  }
).Telegram?.WebApp;

if (tgWebApp) {
  tgWebApp.ready?.();
  tgWebApp.expand?.();
}

const params = new URLSearchParams(window.location.search);
const isMiniApp =
  window.location.pathname.startsWith('/miniapp') ||
  params.get('app') === 'miniapp' ||
  (Boolean(tgWebApp?.initData) && params.get('full') !== '1');

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>{isMiniApp ? <TelegramMiniApp /> : <App />}</React.StrictMode>,
);

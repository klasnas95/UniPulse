import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import { AdminMiniApp } from './components/AdminMiniApp';
import { TelegramMiniApp } from './components/TelegramMiniApp';
import './index.css';

interface TgWin {
  Telegram?: { WebApp?: { ready?: () => void; expand?: () => void; initData?: string } };
}

const params = new URLSearchParams(window.location.search);
const hasTgHash = window.location.hash.includes('tgWebApp');
const isAdminMiniApp =
  window.location.pathname.startsWith('/admin-miniapp') ||
  params.get('app') === 'admin_miniapp';
const isStudentMiniApp =
  !isAdminMiniApp &&
  (window.location.pathname.startsWith('/miniapp') ||
    params.get('app') === 'miniapp' ||
    (hasTgHash && params.get('full') !== '1'));

// Грузим Telegram WebApp SDK асинхронно ТОЛЬКО в Mini App, чтобы сайт на телефоне без VPN никогда не зависал на telegram.org
if (isAdminMiniApp || isStudentMiniApp) {
  const initTg = () => {
    const wa = (window as unknown as TgWin).Telegram?.WebApp;
    wa?.ready?.();
    wa?.expand?.();
  };
  if ((window as unknown as TgWin).Telegram?.WebApp) {
    initTg();
  } else {
    const script = document.createElement('script');
    script.src = 'https://telegram.org/js/telegram-web-app.js';
    script.async = true;
    script.onload = initTg;
    document.head.appendChild(script);
  }
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {isAdminMiniApp ? <AdminMiniApp /> : isStudentMiniApp ? <TelegramMiniApp /> : <App />}
  </React.StrictMode>,
);

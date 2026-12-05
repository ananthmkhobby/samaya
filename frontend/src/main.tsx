import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter} from 'react-router-dom';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {AuthProvider} from './auth';
import {App} from './App';
import {ToastProvider} from './components/kit';
import './style.css';

const qc = new QueryClient({defaultOptions: {queries: {refetchOnWindowFocus: false, retry: 1}}});
createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={qc}><BrowserRouter><ToastProvider><AuthProvider><App /></AuthProvider></ToastProvider></BrowserRouter></QueryClientProvider></StrictMode>);

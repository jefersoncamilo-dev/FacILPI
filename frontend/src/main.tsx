import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import { ToastProvider } from './components/ui/toast'
import './index.css'
import { aplicarAparencia } from './lib/aparencia'
import { instalarValidacaoEmPortugues } from './lib/validacaoNativa'

// Tema e visual simples antes do primeiro desenho, para não piscar.
aplicarAparencia()
// E3.4: mensagens de validação do navegador em português.
instalarValidacaoEmPortugues()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {/* E3.1: feedback visual padronizado, montado uma vez para o app todo. */}
    <ToastProvider>
      <App />
    </ToastProvider>
  </React.StrictMode>,
)

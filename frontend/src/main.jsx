import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import Gate from './Gate.jsx'
import { IS_CLOUD } from './net.js'
import './styles.css'
if (IS_CLOUD && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
createRoot(document.getElementById('root')).render(IS_CLOUD ? <App /> : <Gate />)

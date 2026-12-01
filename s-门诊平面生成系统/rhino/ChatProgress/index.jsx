import React from 'react';
import { createRoot } from 'react-dom/client';
import { RunTree } from './run-tree';

const bridge = window.chrome.webview;
const root = createRoot(document.getElementById('root'));
bridge.addEventListener('message', ({data}) => root.render(<RunTree model={data}/>));
window.addEventListener('wheel', event => {
  if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  event.preventDefault();
  const unit = event.deltaMode === 1 ? 20 : event.deltaMode === 2 ? window.innerHeight : 1;
  bridge.postMessage({scroll: event.deltaY * unit});
}, {passive: false});
new ResizeObserver(([entry]) => bridge.postMessage({height: Math.ceil(entry.contentRect.height)}))
  .observe(document.getElementById('root'));
bridge.postMessage({ready: true});

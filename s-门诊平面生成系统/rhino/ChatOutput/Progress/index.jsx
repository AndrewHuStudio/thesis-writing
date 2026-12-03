import React from 'react';
import { createRoot } from 'react-dom/client';
import { RunTree } from './run-tree';
import { forwardTranscriptWheel } from '../Shared/transcript-wheel';

const bridge = window.chrome.webview;
const root = createRoot(document.getElementById('root'));
bridge.addEventListener('message', ({data}) => root.render(<RunTree model={data}/>));
window.addEventListener('wheel', event => forwardTranscriptWheel(event, scroll => bridge.postMessage({scroll})),
  {passive: false});
new ResizeObserver(([entry]) => bridge.postMessage({height: Math.ceil(entry.contentRect.height)}))
  .observe(document.getElementById('root'));
bridge.postMessage({ready: true});

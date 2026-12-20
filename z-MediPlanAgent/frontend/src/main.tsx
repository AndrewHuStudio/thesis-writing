import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './styles/global.css'

const root = document.getElementById('root')
if (!root) {
  throw new Error('MediPlan root element is missing')
}

const Review = lazy(() => import('./features/artifacts/review/Review'))
const ReviewProcess = lazy(() => import('./features/artifacts/review/ReviewProcess'))
const review = new URLSearchParams(location.search).get('review')

createRoot(root).render(
  <StrictMode>
    {review === 'process' || review === 'compare' ? <Suspense fallback="载入审查方案…">
      {review === 'process' ? <ReviewProcess /> : <Review />}
    </Suspense> : <App />}
  </StrictMode>,
)

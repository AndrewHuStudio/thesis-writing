import { createRoot } from 'react-dom/client'
import { loadProcess } from '../../../contracts/reviewProcess'
import '../../../styles/global.css'
import { Process } from './Process'

const data = JSON.parse(document.getElementById('review-data')!.textContent!)
createRoot(document.getElementById('root')!).render(<Process cases={loadProcess(data)} />)

import { lazy } from 'react'
import { BookOpen } from 'lucide-react'
import type { FrontendExtension } from '@/extensions/types'

export const AStockResearchPage = lazy(() => import('./Page').then(m => ({ default: m.AStockResearchPage })))

const extension: FrontendExtension = {
  id: 'official.astock-research',
  apiVersion: 1,
  routes: [
    { id: 'astock-research', path: '/astock-research', component: AStockResearchPage },
  ],
  navigation: [
    { id: 'astock-research', routeId: 'astock-research', label: '研究数据', icon: BookOpen, order: 0.8 },
  ],
}

export default extension

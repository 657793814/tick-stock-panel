import { lazy } from 'react'
import { Target } from 'lucide-react'
import type { FrontendExtension } from '@/extensions/types'

export const RecommendPage = lazy(() => import('./Page').then(m => ({ default: m.RecommendPage })))

const extension: FrontendExtension = {
  id: 'official.recommend',
  apiVersion: 1,
  routes: [
    { id: 'recommend', path: '/recommend', component: RecommendPage },
  ],
  navigation: [
    { id: 'recommend', routeId: 'recommend', label: '智能选股', icon: Target, order: 0.55 },
  ],
}

export default extension

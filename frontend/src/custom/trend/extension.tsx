import { lazy } from 'react'
import { TrendingUp } from 'lucide-react'
import type { FrontendExtension } from '@/extensions/types'

export const TrendPage = lazy(() => import('./Page').then(m => ({ default: m.TrendPage })))

const extension: FrontendExtension = {
  id: 'official.trend',
  apiVersion: 1,
  routes: [
    { id: 'trend', path: '/trend', component: TrendPage },
  ],
  navigation: [
    { id: 'trend', routeId: 'trend', label: '趋势研判', icon: TrendingUp, order: 0.6 },
  ],
}

export default extension

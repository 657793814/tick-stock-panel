import { lazy } from 'react'
import { Database } from 'lucide-react'
import type { FrontendExtension } from '@/extensions/types'

export const ReferenceDataPage = lazy(() => import('./Page').then(m => ({ default: m.ReferenceDataPage })))

const extension: FrontendExtension = {
  id: 'official.reference-data',
  apiVersion: 1,
  routes: [
    { id: 'reference-data', path: '/reference-data', component: ReferenceDataPage },
  ],
  navigation: [
    { id: 'reference-data', routeId: 'reference-data', label: '参考数据', icon: Database, order: 0.85 },
  ],
}

export default extension

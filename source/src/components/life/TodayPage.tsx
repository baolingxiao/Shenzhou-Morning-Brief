import { ProactiveDailyPanel } from './ProactiveDailyPanel'

type TodayPageProps = {
  state?: {
    data?: unknown
    loading?: boolean
    refreshing?: boolean
    error?: Error | null
    retry?: () => void
  }
}

export function TodayPage(_props: TodayPageProps) {
  return <ProactiveDailyPanel />
}

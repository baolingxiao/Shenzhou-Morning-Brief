import { ProactiveDailyPanel } from './components/life/ProactiveDailyPanel'
import { SetupPanel } from './components/life/SetupPanel'
import { UserSessionProvider } from './contexts/UserSessionContext'

export default function App() {
  return (
    <UserSessionProvider>
      <div className="min-h-screen bg-shenzhou-bg text-shenzhou-text">
        <header className="border-b border-shenzhou-border/80 px-4 py-5 md:px-8">
          <p className="text-[11px] uppercase tracking-[0.22em] text-shenzhou-text-soft">Shenzhou</p>
          <h1 className="mt-1 text-xl font-medium text-shenzhou-accent">Morning Brief</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-shenzhou-text-muted">
            打开就能用，不用注册或登录。点「生成今晨简报」即可拉取新闻；语音播报需要时再到 API 配置里填入你自己的密钥。X 是可选项。
          </p>
        </header>
        <main className="mx-auto grid max-w-5xl gap-4 px-4 py-5 md:px-8">
          <SetupPanel />
          <ProactiveDailyPanel />
        </main>
      </div>
    </UserSessionProvider>
  )
}

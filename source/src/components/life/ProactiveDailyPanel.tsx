/**
 * @fileoverview User-facing Morning Brief, wake controls, Human State check-in,
 * task-aging warning, and proactive notification center.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlarmClock, Bell, ExternalLink, LoaderCircle, RadioTower, Sparkles } from 'lucide-react'
import {
  disconnectXConnection,
  fetchCurrentWakeWeather,
  fetchProactiveCapabilities,
  fetchProactiveInterestProfile,
  fetchProactiveNotifications,
  fetchXConnectionStatus,
  fetchWakeConfiguration,
  generateProactivePodcast,
  generateProactiveMorningBrief,
  reactToProactiveNotification,
  recordAutomaticWakePlayback,
  refreshProactiveMorningNews,
  saveProactiveInterestProfile,
  saveWakeConfiguration,
  startXOAuthConnection,
  submitMorningNewsFeedback,
  submitMorningState,
  type DailyBrief,
  type ProactiveCapabilities,
  type ProactiveMorningBrief,
  type ProactiveNotification,
  type ProactivePodcastEpisode,
  type ProactiveNewsFeedback,
  type ProactiveNewsFeedbackResult,
  type ProactiveInterestProfile,
  type WakeConfiguration,
  type XConnectionStatus,
} from '../../lib/lifeApi'
import { formatDateTime } from './lifeFormat'
import {
  NewsPodcastPlayer,
  type AutomaticWakePlaybackRequest,
} from './NewsPodcastPlayer'
import { NEWS_TOPIC_CHOICES } from '../../lib/newsTopics'
import { useWakeAlarm } from '../../hooks/useWakeAlarm'
import { openSetupPanel } from './SetupPanel'

const ACTION_LABELS: Record<ProactiveNotification['actions'][number], string> = {
  ACCEPT: '接受',
  DEFER: '稍后处理',
  REJECT: '拒绝',
  ASK_WHY: '为什么',
}

const WEEKDAYS = [
  { value: 0, label: '一' },
  { value: 1, label: '二' },
  { value: 2, label: '三' },
  { value: 3, label: '四' },
  { value: 4, label: '五' },
  { value: 5, label: '六' },
  { value: 6, label: '日' },
]

export function ProactiveDailyPanel({ initialBrief }: { initialBrief?: DailyBrief | null }) {
  const projectedBrief = useMemo<ProactiveMorningBrief | null>(() => {
    if (!initialBrief?.first_action) return null
    return {
      id: initialBrief.id,
      brief_date: initialBrief.brief_date,
      generated_at: initialBrief.generated_at,
      summary: initialBrief.summary,
      fixed_events: initialBrief.fixed_events,
      core_tasks: initialBrief.core_tasks,
      deferred_risk: initialBrief.deferred_risk,
      news_items: initialBrief.news_items,
      knowledge_item: initialBrief.knowledge_item,
      podcast: initialBrief.podcast || null,
      first_action: initialBrief.first_action,
      state_checkin: initialBrief.state_checkin,
      delivery_status: initialBrief.delivery_status,
      delivered_at: initialBrief.delivered_at,
      opened_at: initialBrief.opened_at,
      state_response: initialBrief.state_response,
    }
  }, [initialBrief])
  const [brief, setBrief] = useState<ProactiveMorningBrief | null>(projectedBrief)
  const [config, setConfig] = useState<WakeConfiguration | null>(null)
  const [capabilities, setCapabilities] = useState<ProactiveCapabilities | null>(null)
  const [interests, setInterests] = useState<ProactiveInterestProfile | null>(null)
  const [xStatus, setXStatus] = useState<XConnectionStatus | null>(null)
  const [notifications, setNotifications] = useState<ProactiveNotification[]>([])
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [autoStartRequest, setAutoStartRequest] = useState<AutomaticWakePlaybackRequest | null>(null)
  const autoStartPromiseRef = useRef<{
    requestId: string
    resolve: () => void
    reject: (reason: Error) => void
  } | null>(null)

  useEffect(() => {
    let active = true
    void Promise.all([
      fetchWakeConfiguration(),
      fetchProactiveCapabilities(),
      fetchProactiveNotifications(),
      fetchProactiveInterestProfile(),
      fetchXConnectionStatus(false),
    ]).then(([nextConfig, nextCapabilities, nextNotifications, nextInterests, nextXStatus]) => {
      if (!active) return
      setConfig(nextConfig)
      setCapabilities(nextCapabilities)
      setNotifications(nextNotifications)
      setInterests(nextInterests)
      setXStatus(nextXStatus)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : '主动生活服务读取失败')
    })
    return () => { active = false }
  }, [])

  const generateBrief = async () => {
    setBusy('brief')
    setError('')
    setMessage('')
    try {
      const next = await generateProactiveMorningBrief()
      setBrief(next)
      setMessage('今晨简报已生成并保存。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '今晨简报生成失败')
    } finally {
      setBusy(null)
    }
  }

  const saveWake = async () => {
    if (!config) return
    setBusy('wake')
    setError('')
    try {
      setConfig(await saveWakeConfiguration(config))
      setMessage(config.wake_enabled ? '起床提醒已开启。' : '起床提醒已关闭。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '起床设置保存失败')
    } finally {
      setBusy(null)
    }
  }

  const refreshNews = async () => {
    if (!brief) throw new Error('请先生成今晨简报')
    const next = await refreshProactiveMorningNews(brief.id)
    setBrief(next)
    setMessage(next.news_items.length > 0
      ? `已从真实外部来源更新 ${next.news_items.length} 条新闻；原播客稿已失效。`
      : '外部新闻源暂时没有通过筛选的内容；没有生成新闻。')
  }

  const generatePodcast = async () => {
    if (!brief) throw new Error('请先生成今晨简报')
    const podcast = await generateProactivePodcast(brief.id)
    setBrief((current) => current ? { ...current, podcast } : current)
    setMessage(podcast.provider.startsWith('doubao')
      ? '豆包 Pro 已按 450–600 字晨报主编规范生成中文播客稿。'
      : '中文稿未通过审核；系统不会朗读英文原文或不合格半成品。')
    return podcast
  }

  const handleAutoStartResult = useCallback((requestId: string, playbackError?: string) => {
    const pending = autoStartPromiseRef.current
    if (!pending || pending.requestId !== requestId) return
    autoStartPromiseRef.current = null
    setAutoStartRequest(null)
    if (playbackError) pending.reject(new Error(playbackError))
    else pending.resolve()
  }, [])

  const executeAutomaticWake = useCallback(async ({ targetAt }: { targetAt: string }) => {
    setBusy('auto-wake')
    setError('')
    setMessage('起床声已播放，正在获取实时天气和今日新闻…')
    try {
      const [weather, nextBrief] = await Promise.all([
        fetchCurrentWakeWeather(),
        generateProactiveMorningBrief(),
      ])
      let episode: ProactivePodcastEpisode
      if (nextBrief.news_items.length > 0) {
        episode = nextBrief.podcast || await generateProactivePodcast(nextBrief.id)
      } else {
        const noNewsScript = [
          '今天还没有通过来源筛选的可靠新闻，我不凑数。',
          nextBrief.first_action ? `今天的第一步是：${nextBrief.first_action}` : '',
        ].filter(Boolean).join('')
        episode = {
          title: '沈昼早间唤醒',
          script: noNewsScript,
          language: 'zh-CN',
          duration_seconds: 30,
          generated_at: new Date().toISOString(),
          provider: 'deterministic_no_news',
          playback_mode: 'openai_realtime',
          rules_version: 'no-news-truth-v1',
          source_urls: [],
          topics: [],
        }
      }
      const hydrated = { ...nextBrief, podcast: episode }
      setBrief(hydrated)
      // The player may be mounting for the first time here. Let React finish
      // the StrictMode mount/cleanup probe before starting a real WebRTC call,
      // otherwise the development runtime can close the new transport at once.
      await new Promise<void>((resolve) => window.setTimeout(resolve, 0))
      const requestId = crypto.randomUUID()
      const started = new Promise<void>((resolve, reject) => {
        autoStartPromiseRef.current = { requestId, resolve, reject }
      })
      setAutoStartRequest({ requestId, episode, weather })
      await started
      await recordAutomaticWakePlayback({
        brief_id: nextBrief.id,
        target_at: targetAt,
        weather_available: weather.available,
      })
      setMessage(weather.available
        ? `${weather.city} 实时天气已验证，Realtime 正在自动播放天气和 Morning Brief。`
        : '天气源暂时不可用，系统已如实说明并继续播放 Morning Brief。')
    } catch (reason) {
      const nextError = reason instanceof Error ? reason : new Error('自动唤醒启动失败')
      setError(nextError.message)
      throw nextError
    } finally {
      setBusy(null)
    }
  }, [])

  const wakeAlarm = useWakeAlarm({ config, onWake: executeAutomaticWake })

  const armWake = async () => {
    setError('')
    setMessage('')
    try {
      const target = await wakeAlarm.arm()
      setMessage(`已武装 ${new Intl.DateTimeFormat('zh-CN', {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(target)} 的自动唤醒；刚才的短声表示音频权限已解锁。`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法武装自动唤醒')
    }
  }

  const saveNewsFeedback = async (
    feedback: ProactiveNewsFeedback,
  ): Promise<ProactiveNewsFeedbackResult> => {
    if (!brief) throw new Error('请先生成今晨简报')
    const result = await submitMorningNewsFeedback(brief.id, feedback)
    setInterests(result.profile)
    const requested = result.feedback.requested_topics.length
    setMessage(requested > 0
      ? `新闻反馈已保存；明天会优先从你选择的 ${requested} 个主题挑选真实新闻。`
      : '今天的新闻反馈已保存。')
    return result
  }

  const saveInterests = async () => {
    if (!interests) return
    setBusy('interests')
    setError('')
    try {
      setInterests(await saveProactiveInterestProfile(interests))
      setMessage('新闻与知识兴趣已保存。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '兴趣设置保存失败')
    } finally {
      setBusy(null)
    }
  }

  const connectX = async () => {
    setBusy('x-connect')
    setError('')
    try {
      const result = await startXOAuthConnection()
      if (!result.authorization_url) throw new Error('X 授权地址为空')
      const popup = window.open(result.authorization_url, 'shenzhou-x-oauth', 'popup,width=600,height=760')
      if (!popup) throw new Error('浏览器拦截了 X 授权窗口，请允许弹窗后重试')
      setMessage('请在新窗口授权 X；沉昼只申请读取权限。')
      const refresh = async () => {
        try {
          setXStatus(await fetchXConnectionStatus(true))
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'X 连接验证失败')
        }
      }
      const onMessage = (event: MessageEvent) => {
        const value = event.data as { type?: string } | null
        if (value?.type !== 'shenzhou-x-oauth') return
        window.removeEventListener('message', onMessage)
        void refresh()
      }
      window.addEventListener('message', onMessage)
      window.addEventListener('focus', () => window.setTimeout(() => void refresh(), 500), { once: true })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法开始 X 授权')
    } finally {
      setBusy(null)
    }
  }

  const disconnectX = async () => {
    if (!window.confirm('只删除沈昼本机保存的 X OAuth token，不会取消你在 X 里关注的账号。确定断开吗？')) return
    setBusy('x-disconnect')
    setError('')
    try {
      await disconnectXConnection()
      setXStatus(await fetchXConnectionStatus(false))
      setMessage('已断开 X；晨报会继续使用其他真实来源。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'X 断开失败')
    } finally {
      setBusy(null)
    }
  }

  const checkIn = async (value: 'LOW' | 'NORMAL' | 'HIGH') => {
    if (!brief) return
    setBusy(`state:${value}`)
    setError('')
    try {
      const response = await submitMorningState(brief.id, value)
      const state = response.human_state as Record<string, unknown> | undefined
      const energy = typeof state?.energy === 'string' ? state.energy : value
      setBrief({ ...brief, state_response: { value: energy, received_at: new Date().toISOString() } })
      setMessage('状态已更新，新的日程草案已按当前精力重新计算；确认前不会写入日历。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '状态更新失败')
    } finally {
      setBusy(null)
    }
  }

  const react = async (
    item: ProactiveNotification,
    reaction: ProactiveNotification['actions'][number],
  ) => {
    setBusy(`notification:${item.id}`)
    setError('')
    try {
      const response = await reactToProactiveNotification(item.id, reaction)
      const action = response.action as Record<string, unknown> | undefined
      const actionStatus = typeof action?.status === 'string' ? action.status : 'recorded'
      setNotifications((rows) => rows.map((row) => row.id === item.id ? { ...row, reaction } : row))
      setMessage(reaction === 'ASK_WHY'
        ? '提醒原因已展开；详情来自服务端记录的 reason code。'
        : `操作已记录：${ACTION_LABELS[reaction]}（${actionStatus}）。`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '通知操作失败')
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="overflow-hidden rounded-shenzhou-md border border-shenzhou-accent/25 bg-[linear-gradient(145deg,rgba(245,215,161,0.10),rgba(17,20,25,0.82)_60%)]">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-shenzhou-border/70 px-4 py-4 md:px-5">
        <div>
          <div className="flex items-center gap-2 text-shenzhou-accent">
            <Sparkles className="h-4 w-4" aria-hidden />
            <h2 className="text-sm font-medium">Morning Brief</h2>
          </div>
          <p className="mt-1 text-xs leading-5 text-shenzhou-text-muted">
            起床提醒、今日安排、状态调整和主动通知都在这里。
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setSettingsOpen((value) => !value)}
            className="min-h-9 rounded-full border border-shenzhou-border px-3 text-xs text-shenzhou-text-muted hover:border-shenzhou-border-strong hover:text-shenzhou-text"
          >
            <AlarmClock className="mr-1.5 inline h-3.5 w-3.5" aria-hidden />
            起床设置
          </button>
          <button
            type="button"
            onClick={generateBrief}
            disabled={busy !== null}
            className="min-h-9 rounded-full bg-shenzhou-accent px-3.5 text-xs font-medium text-shenzhou-bg disabled:opacity-45"
          >
            {busy === 'brief' && <LoaderCircle className="mr-1.5 inline h-3.5 w-3.5 animate-spin" aria-hidden />}
            {brief ? '打开今晨简报' : '生成今晨简报'}
          </button>
          {wakeAlarm.armed && (
            <span className="self-center rounded-full border border-shenzhou-green/40 px-2.5 py-1 text-[10px] text-shenzhou-green">
              明早自动唤醒已武装
            </span>
          )}
        </div>
      </header>

      {settingsOpen && config && (
        <div className="grid gap-4 border-b border-shenzhou-border/70 bg-shenzhou-bg/35 px-4 py-4 md:grid-cols-[1fr_auto] md:px-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex items-center gap-2 text-xs text-shenzhou-text">
              <input
                type="checkbox"
                checked={config.wake_enabled}
                onChange={(event) => setConfig({ ...config, wake_enabled: event.target.checked })}
              />
              自动起床提醒
            </label>
            <label className="grid gap-1 text-[11px] text-shenzhou-text-muted">
              提醒时间
              <input
                aria-label="起床提醒时间"
                type="time"
                value={config.wake_time.slice(0, 5)}
                onChange={(event) => setConfig({ ...config, wake_time: event.target.value })}
                className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-shenzhou-text">
              <input
                type="checkbox"
                checked={config.news_enabled}
                onChange={(event) => setConfig({ ...config, news_enabled: event.target.checked })}
              />
              精选新闻
            </label>
            <label className="flex items-center gap-2 text-xs text-shenzhou-text">
              <input
                type="checkbox"
                checked={config.knowledge_enabled}
                onChange={(event) => setConfig({ ...config, knowledge_enabled: event.target.checked })}
              />
              5 分钟知识
            </label>
            <label className="flex items-center gap-2 text-xs text-shenzhou-text">
              <input
                type="checkbox"
                checked={config.weather_enabled}
                onChange={(event) => setConfig({ ...config, weather_enabled: event.target.checked })}
              />
              语音天气
            </label>
            <label className="grid gap-1 text-[11px] text-shenzhou-text-muted">
              天气城市
              <select
                aria-label="天气城市"
                value={config.weather_city}
                onChange={(event) => setConfig({
                  ...config,
                  weather_city: event.target.value === 'New York' ? 'New York' : 'Charlotte',
                })}
                className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
              >
                <option value="Charlotte">Charlotte</option>
                <option value="New York">New York</option>
              </select>
            </label>
          </div>
          <button
            type="button"
            onClick={saveWake}
            disabled={busy !== null}
            className="min-h-9 self-end rounded-full border border-shenzhou-accent/50 px-4 text-xs text-shenzhou-accent disabled:opacity-45"
          >
            保存设置
          </button>
          <div className="text-[11px] leading-5 text-shenzhou-text-soft md:col-span-2">
            {capabilities?.app_notification ? '应用内提醒可用' : '应用内提醒不可用'} · 网页语音唤醒需要先武装 · 当前时区 {config.timezone}
          </div>
          <div className="flex flex-wrap items-center gap-2 rounded-shenzhou-sm border border-shenzhou-accent/25 bg-shenzhou-card/55 p-3 md:col-span-2">
            <button
              type="button"
              onClick={() => {
                if (wakeAlarm.armed) wakeAlarm.disarm()
                else void armWake()
              }}
              className="min-h-9 rounded-full bg-shenzhou-accent px-4 text-xs font-medium text-shenzhou-bg"
            >
              {wakeAlarm.armed ? '取消明早自动唤醒' : '武装明早自动唤醒'}
            </button>
            <button
              type="button"
              onClick={() => void wakeAlarm.testNow().catch(() => undefined)}
              disabled={busy !== null}
              className="min-h-9 rounded-full border border-shenzhou-accent/50 px-4 text-xs text-shenzhou-accent disabled:opacity-45"
            >
              {busy === 'auto-wake' ? '正在预演…' : '立即测试天气 + 晨报'}
            </button>
            <span className="text-[11px] leading-5 text-shenzhou-text-muted" role="status">
              {wakeAlarm.armed && wakeAlarm.targetAt
                ? `已武装：${new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(wakeAlarm.targetAt))}`
                : wakeAlarm.status === 'complete'
                  ? '今日自动唤醒已启动。'
                  : '点击时会短暂播声并申请麦克风权限，确保明早可以自动出声。'}
            </span>
            {wakeAlarm.error && <span className="text-[11px] text-shenzhou-red">{wakeAlarm.error}</span>}
          </div>
          {xStatus && (
            <div className="grid gap-2 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card/55 p-3 md:col-span-2">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-2.5">
                  <RadioTower className="mt-0.5 h-4 w-4 shrink-0 text-shenzhou-accent" aria-hidden />
                  <div>
                    <p className="text-xs font-medium text-shenzhou-text">X（原推特）资讯来源 · 可选</p>
                    <p className="mt-1 text-[11px] leading-5 text-shenzhou-text-muted">
                      {!xStatus.configured
                        ? 'OAuth 凭证尚未配置。这是可选项：不配也能用出版社 RSS、Bluesky 和 Hacker News。'
                        : xStatus.requires_credits
                          ? '授权已保存，但 X API 账户缺少可用 credits。'
                          : xStatus.connected
                            ? `已连接${xStatus.username ? ` @${xStatus.username}` : ''}；晨报会筛选你关注的大号。`
                            : xStatus.health === 'AUTH_EXPIRED'
                              ? '授权已失效，需要重新连接。'
                              : '尚未授权；不会读取你的个人关注时间线。'}
                    </p>
                    <p className="text-[10px] leading-4 text-shenzhou-text-soft">
                      好处：关注时间线比公共搜索更贴近你的信息源，旅游和商业热点更稳。只读 · 粉丝不少于 1 万 · 帖子必须指向可核实的外部原文。
                    </p>
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={openSetupPanel}
                    className="min-h-8 rounded-full border border-shenzhou-border px-3 text-[11px] text-shenzhou-text-muted hover:text-shenzhou-accent"
                  >
                    去首页 API 配置
                  </button>
                  {xStatus.connected ? (
                    <button
                      type="button"
                      onClick={disconnectX}
                      disabled={busy !== null}
                      className="min-h-8 rounded-full border border-shenzhou-border px-3 text-[11px] text-shenzhou-text-muted hover:text-shenzhou-red disabled:opacity-45"
                    >
                      断开 X
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={connectX}
                      disabled={busy !== null || !xStatus.configured}
                      className="min-h-8 rounded-full border border-shenzhou-accent/50 px-3 text-[11px] text-shenzhou-accent disabled:opacity-45"
                    >
                      {busy === 'x-connect' ? '正在连接…' : '连接 X'}
                    </button>
                  )}
                </div>
              </div>
              {!xStatus.configured && (
                <div className="rounded-shenzhou-sm border border-shenzhou-accent/20 bg-shenzhou-bg/35 p-2.5 text-[11px] leading-5 text-shenzhou-text-muted">
                  <p>配置方法：打开 <a className="text-shenzhou-accent" href="https://developer.x.com/en/portal/dashboard" target="_blank" rel="noreferrer">X Developer Portal</a>，创建 App 并启用 OAuth 2.0（Read）。Callback URI 填 <code className="text-shenzhou-accent">{xStatus.redirect_uri || 'http://127.0.0.1:8766/api/x/oauth/callback'}</code>。把 Client ID / Secret 填进首页「API 配置」并保存，再回到这里点「连接 X」。</p>
                </div>
              )}
            </div>
          )}
          <div className="grid gap-2 md:col-span-2">
            <span className="text-[11px] text-shenzhou-text-muted">提醒星期</span>
            <div className="flex flex-wrap gap-1.5">
              {WEEKDAYS.map((day) => {
                const selected = config.weekdays.includes(day.value)
                return (
                  <button
                    key={day.value}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setConfig({
                      ...config,
                      weekdays: selected
                        ? config.weekdays.filter((value) => value !== day.value)
                        : [...config.weekdays, day.value].sort(),
                    })}
                    className={`h-8 w-8 rounded-full border text-[11px] ${selected ? 'border-shenzhou-accent/60 bg-shenzhou-accent-soft text-shenzhou-accent' : 'border-shenzhou-border text-shenzhou-text-muted'}`}
                  >
                    {day.label}
                  </button>
                )
              })}
            </div>
          </div>
          {interests && (
            <div className="grid gap-3 md:col-span-2">
              <div className="grid gap-2">
                <span className="text-[11px] text-shenzhou-text-muted">每日播客领域</span>
                <div className="flex flex-wrap gap-1.5">
                  {NEWS_TOPIC_CHOICES.map((topic) => {
                    const selected = interests.interest_topics.includes(topic.value)
                    return (
                      <button
                        key={topic.value}
                        type="button"
                        aria-pressed={selected}
                        onClick={() => setInterests({
                          ...interests,
                          interest_topics: selected
                            ? interests.interest_topics.filter((value) => value !== topic.value)
                            : [...interests.interest_topics, topic.value],
                          priority_topics: selected
                            ? interests.priority_topics.filter((value) => value !== topic.value)
                            : interests.priority_topics,
                        })}
                        className={`min-h-8 rounded-full border px-3 text-[11px] ${selected ? 'border-shenzhou-accent/60 bg-shenzhou-accent-soft text-shenzhou-accent' : 'border-shenzhou-border text-shenzhou-text-muted'}`}
                      >
                        {topic.label}
                      </button>
                    )
                  })}
                </div>
              </div>
              <div className="grid gap-3 md:grid-cols-[1fr_1fr_auto]">
                <label className="grid gap-1 text-[11px] text-shenzhou-text-muted">
                多给我的主题（逗号分隔）
                <input
                  value={interests.priority_topics.join(', ')}
                  onChange={(event) => setInterests({ ...interests, priority_topics: splitTopics(event.target.value) })}
                  className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
                  placeholder="AI, 科技, 软件工程"
                />
                </label>
                <label className="grid gap-1 text-[11px] text-shenzhou-text-muted">
                少给我的主题（逗号分隔）
                <input
                  value={interests.avoid_topics.join(', ')}
                  onChange={(event) => setInterests({ ...interests, avoid_topics: splitTopics(event.target.value) })}
                  className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
                  placeholder="娱乐八卦"
                />
                </label>
                <button
                type="button"
                onClick={saveInterests}
                disabled={busy !== null}
                className="min-h-9 self-end rounded-full border border-shenzhou-border px-3 text-xs text-shenzhou-text-muted hover:text-shenzhou-accent disabled:opacity-45"
              >
                保存兴趣
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {(message || error) && (
        <div className={`border-b border-shenzhou-border/70 px-4 py-2.5 text-xs ${error ? 'text-shenzhou-red' : 'text-shenzhou-accent'}`} role="status">
          {error || message}
        </div>
      )}

      {brief ? (
        <div className="grid gap-4 p-4 md:p-5">
          <div className="rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-bg/35 p-4">
            <p className="text-[11px] uppercase tracking-[0.16em] text-shenzhou-text-soft">第一步</p>
            <p className="mt-2 text-base leading-7 text-shenzhou-text">{brief.first_action}</p>
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            <BriefList title="固定安排" rows={brief.fixed_events.map((row) => ({
              key: row.id || `${row.title}-${row.start_at}`,
              title: row.title || '未命名安排',
              meta: row.start_at ? formatDateTime(row.start_at) : '',
            }))} empty="今天没有固定安排" />
            <BriefList title="核心任务" rows={brief.core_tasks.map((row) => ({
              key: row.task_id || row.title || '',
              title: row.title || '未命名任务',
              meta: `${row.planned_minutes || 0} 分钟${row.life_domain ? ` · ${row.life_domain}` : ''}`,
            }))} empty="今天没有核心任务" />
            <BriefList title="拖延风险" rows={brief.deferred_risk ? [{
              key: brief.deferred_risk.task_id || brief.deferred_risk.title || '',
              title: brief.deferred_risk.title || '延期任务',
              meta: `已延期 ${brief.deferred_risk.defer_count || 0} 次 · ${brief.deferred_risk.strategy || 'REASSESS'}`,
            }] : []} empty="当前没有反复拖延的任务" />
          </div>

          <div className="rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card/55 p-4">
            <p className="text-sm font-medium text-shenzhou-text">{brief.state_checkin?.question || '今天感觉怎么样？'}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {(brief.state_checkin?.options || [
                { value: 'LOW' as const, label: '😫 很累' },
                { value: 'NORMAL' as const, label: '🙂 一般' },
                { value: 'HIGH' as const, label: '⚡ 很好' },
              ]).map((option) => (
                <button
                  key={option.value}
                  type="button"
                  onClick={() => checkIn(option.value)}
                  disabled={busy !== null}
                  className="min-h-9 rounded-full border border-shenzhou-border px-3 text-xs text-shenzhou-text-muted hover:border-shenzhou-accent/50 hover:text-shenzhou-accent disabled:opacity-45"
                >
                  {option.label}
                </button>
              ))}
              {typeof brief.state_response?.value === 'string' && brief.state_response.value && (
                <span className="self-center text-xs text-shenzhou-accent">当前：{String(brief.state_response.value)}</span>
              )}
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <SourceCards
              title="值得看的新闻"
              empty="今天没有必须知道的重要新闻"
              rows={brief.news_items.map((item) => ({
                title: item.title,
                summary: item.summary,
                source: item.source,
                url: item.url,
              }))}
            />
            <SourceCards
              title="5 分钟知识"
              empty="今天没有合适的知识条目"
              rows={brief.knowledge_item ? [{
                title: brief.knowledge_item.title,
                summary: brief.knowledge_item.summary,
                source: `${brief.knowledge_item.source} · ${brief.knowledge_item.estimated_read_time || 5} 分钟`,
                url: brief.knowledge_item.url,
              }] : []}
            />
          </div>

          <NewsPodcastPlayer
            episode={brief.podcast}
            newsItems={brief.news_items}
            onGenerate={generatePodcast}
            onRefresh={refreshNews}
            onFeedback={saveNewsFeedback}
            autoStartRequest={autoStartRequest}
            onAutoStartResult={handleAutoStartResult}
          />
        </div>
      ) : (
        <div className="px-4 py-8 text-center text-xs leading-6 text-shenzhou-text-muted">
          点击“生成今晨简报”，沈昼会读取今天的日程、任务、拖延风险和状态，但不会在未确认时改写日历。
        </div>
      )}

      <div className="border-t border-shenzhou-border/70 px-4 py-4 md:px-5">
        <div className="flex items-center gap-2">
          <Bell className="h-4 w-4 text-shenzhou-accent" aria-hidden />
          <h3 className="text-sm font-medium text-shenzhou-text">通知中心</h3>
          <span className="text-[11px] text-shenzhou-text-soft">{notifications.length}</span>
        </div>
        {notifications.length > 0 ? (
          <div className="mt-3 grid gap-2">
            {notifications.slice(0, 8).map((item) => (
              <article key={item.id} className="rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-bg/25 p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-xs font-medium text-shenzhou-text">{item.title}</p>
                    <p className="mt-1 text-xs leading-5 text-shenzhou-text-muted">{item.body}</p>
                  </div>
                  <span className="rounded-full border border-shenzhou-border px-2 py-0.5 text-[10px] text-shenzhou-text-soft">{item.priority}</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {item.reaction ? (
                    <span className="text-[11px] text-shenzhou-accent">已操作：{ACTION_LABELS[item.reaction as keyof typeof ACTION_LABELS] || item.reaction}</span>
                  ) : item.actions.map((action) => (
                    <button
                      key={action}
                      type="button"
                      onClick={() => react(item, action)}
                      disabled={busy !== null}
                      className="rounded-full border border-shenzhou-border px-2.5 py-1 text-[11px] text-shenzhou-text-muted hover:border-shenzhou-accent/50 hover:text-shenzhou-accent disabled:opacity-45"
                    >
                      {ACTION_LABELS[action]}
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <p className="mt-3 text-xs text-shenzhou-text-muted">当前没有主动通知。</p>
        )}
      </div>
    </section>
  )
}

function BriefList({ title, rows, empty }: {
  title: string
  rows: Array<{ key: string; title: string; meta: string }>
  empty: string
}) {
  return (
    <div className="rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card/45 p-3.5">
      <p className="text-xs font-medium text-shenzhou-text">{title}</p>
      {rows.length > 0 ? (
        <div className="mt-2 grid gap-2">
          {rows.map((row) => (
            <div key={row.key}>
              <p className="text-xs text-shenzhou-text">{row.title}</p>
              {row.meta && <p className="mt-0.5 text-[11px] text-shenzhou-text-soft">{row.meta}</p>}
            </div>
          ))}
        </div>
      ) : <p className="mt-2 text-[11px] text-shenzhou-text-muted">{empty}</p>}
    </div>
  )
}

function SourceCards({ title, rows, empty }: {
  title: string
  rows: Array<{ title: string; summary?: string; source: string; url: string }>
  empty: string
}) {
  return (
    <div className="rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card/45 p-3.5">
      <p className="text-xs font-medium text-shenzhou-text">{title}</p>
      {rows.length > 0 ? (
        <div className="mt-2 grid gap-2">
          {rows.map((row) => (
            <a
              key={row.url}
              href={row.url}
              target="_blank"
              rel="noreferrer"
              className="group rounded-shenzhou-sm border border-transparent p-1.5 hover:border-shenzhou-border"
            >
              <span className="text-xs text-shenzhou-text group-hover:text-shenzhou-accent">
                {row.title}<ExternalLink className="ml-1 inline h-3 w-3" aria-hidden />
              </span>
              {row.summary && <span className="mt-1 block text-[11px] leading-5 text-shenzhou-text-muted">{row.summary}</span>}
              <span className="mt-1 block text-[10px] text-shenzhou-text-soft">来源：{row.source}</span>
            </a>
          ))}
        </div>
      ) : <p className="mt-2 text-[11px] text-shenzhou-text-muted">{empty}</p>}
    </div>
  )
}

function splitTopics(value: string): string[] {
  return [...new Set(value.split(/[,，]/).map((item) => item.trim()).filter(Boolean))].slice(0, 30)
}

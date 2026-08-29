/** User-visible Phase 4 proactive controls and actions. */

import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DailyBrief } from '../../../lib/lifeApi'
import { ProactiveDailyPanel } from '../ProactiveDailyPanel'
import { TodayPage } from '../TodayPage'

const api = vi.hoisted(() => ({
  disconnectXConnection: vi.fn(),
  fetchCurrentWakeWeather: vi.fn(),
  fetchProactiveCapabilities: vi.fn(),
  fetchProactiveInterestProfile: vi.fn(),
  fetchProactiveNotifications: vi.fn(),
  fetchWakeConfiguration: vi.fn(),
  fetchXConnectionStatus: vi.fn(),
  generateProactivePodcast: vi.fn(),
  generateProactiveMorningBrief: vi.fn(),
  reactToProactiveNotification: vi.fn(),
  recordAutomaticWakePlayback: vi.fn(),
  refreshProactiveMorningNews: vi.fn(),
  saveProactiveInterestProfile: vi.fn(),
  saveWakeConfiguration: vi.fn(),
  startXOAuthConnection: vi.fn(),
  submitMorningNewsFeedback: vi.fn(),
  submitMorningState: vi.fn(),
}))

const realtime = vi.hoisted(() => ({
  startRealtimeVoice: vi.fn(async () => true),
  stopRealtimeVoice: vi.fn(),
  toggleMicrophone: vi.fn(),
  interrupt: vi.fn(),
  sendTextEvent: vi.fn(),
  setToolChoice: vi.fn(),
  onEvent: undefined as ((event: { type?: string }) => void) | undefined,
  onFunctionCall: undefined as ((call: {
    name: string
    callId: string
    arguments: Record<string, unknown>
  }) => Promise<Record<string, unknown>>) | undefined,
}))

vi.mock('../../../lib/lifeApi', async (loadOriginal) => ({
  ...await loadOriginal<typeof import('../../../lib/lifeApi')>(),
  ...api,
}))

vi.mock('../../../hooks/useRealtimeVoice', () => ({
  useRealtimeVoice: (options: {
    onEvent?: (event: { type?: string }) => void
    onFunctionCall?: (call: {
      name: string
      callId: string
      arguments: Record<string, unknown>
    }) => Promise<Record<string, unknown>>
  }) => {
    realtime.onEvent = options.onEvent
    realtime.onFunctionCall = options.onFunctionCall
    return {
      status: 'idle',
      isActive: true,
      isConnected: true,
      isSpeaking: false,
      microphoneEnabled: true,
      error: null,
      ...realtime,
    }
  },
}))

const emptyBrief: DailyBrief = {
  id: 'brief-base',
  brief_date: '2026-09-08',
  today: { tasks: [] },
  missions: { goals: [], projects: [] },
  open_loops: [],
  risks: [],
  sources: [],
  top_priorities: [],
  goal_next_actions: [],
  waiting_external: [],
  tomorrow_conflicts: [],
  recent_changes: [],
  deadlines: [],
  open_loops_due: [],
  important_messages: [],
  project_updates: [],
  suggested_focus_blocks: [],
  family_items: [],
  health_admin_items: [],
  career_items: [],
  pending_approvals: [],
  fixed_events: [],
  core_tasks: [],
  deferred_risk: null,
  news_items: [],
  knowledge_item: null,
}

beforeEach(() => {
  vi.clearAllMocks()
  window.localStorage.clear()
  api.fetchWakeConfiguration.mockResolvedValue({
    wake_enabled: false,
    wake_time: '06:50:00',
    timezone: 'America/New_York',
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    brief_enabled: true,
    news_enabled: true,
    knowledge_enabled: true,
    weather_enabled: true,
    weather_city: 'Charlotte',
  })
  api.fetchCurrentWakeWeather.mockResolvedValue({
    available: true,
    provider: 'Open-Meteo',
    city: 'Charlotte',
    observed_at: '2026-09-08T06:49:00-04:00',
    temperature_f: 68,
    condition: '局部多云',
    high_f: 80,
    low_f: 62,
    precipitation_probability: 10,
    spoken_summary: '早上好。Charlotte 现在 68 华氏度，局部多云。',
    source_url: 'https://api.open-meteo.com/v1/forecast',
  })
  api.recordAutomaticWakePlayback.mockResolvedValue(undefined)
  api.fetchProactiveCapabilities.mockResolvedValue({
    app_notification: true,
    push_notification: false,
    voice_playback: false,
    system_alarm: false,
  })
  api.fetchProactiveNotifications.mockResolvedValue([{
    id: 'notice-1',
    title: '计划需要你看一下',
    body: '保存了一份待确认草案。',
    priority: 'P1',
    actions: ['ACCEPT', 'DEFER', 'REJECT', 'ASK_WHY'],
    created_at: '2026-09-08T10:00:00-04:00',
    delivery_status: 'delivered',
  }])
  api.fetchProactiveInterestProfile.mockResolvedValue({
    interest_topics: ['technology'],
    priority_topics: ['ai'],
    avoid_topics: [],
  })
  api.fetchXConnectionStatus.mockResolvedValue({
    configured: true,
    connected: false,
    health: 'DISCONNECTED',
    requires_authorization: true,
    requires_credits: false,
    username: '',
    name: '',
    redirect_uri: 'http://127.0.0.1:8766/api/x/oauth/callback',
    error: '',
  })
  api.startXOAuthConnection.mockResolvedValue({
    ok: true,
    authorization_url: 'https://x.com/i/oauth2/authorize?state=test',
  })
  api.disconnectXConnection.mockResolvedValue(undefined)
  api.generateProactiveMorningBrief.mockResolvedValue({
    id: 'brief-1',
    brief_date: '2026-09-08',
    fixed_events: [{ id: 'class-1', title: 'AI 课程', start_at: '2026-09-08T10:00:00-04:00' }],
    core_tasks: [{ task_id: 'task-1', title: '提交作业', planned_minutes: 30, life_domain: 'OBLIGATION' }],
    deferred_risk: { task_id: 'task-2', title: 'Salesforce', defer_count: 3, strategy: 'SHRINK' },
    news_items: [],
    knowledge_item: null,
    podcast: null,
    first_action: '先起床洗漱吃早餐，然后准备 10:00 的“AI 课程”。',
    state_checkin: {
      question: '今天感觉怎么样？',
      options: [
        { value: 'LOW', label: '😫 很累' },
        { value: 'NORMAL', label: '🙂 一般' },
        { value: 'HIGH', label: '⚡ 很好' },
      ],
    },
  })
  api.saveWakeConfiguration.mockImplementation(async (value) => value)
  api.saveProactiveInterestProfile.mockImplementation(async (value) => value)
  api.submitMorningNewsFeedback.mockImplementation(async (_briefId, value) => ({
    feedback: value,
    profile: {
      interest_topics: ['travel', 'food', 'technology'],
      priority_topics: ['travel', 'food'],
      avoid_topics: [],
    },
    replayed: false,
  }))
  api.generateProactivePodcast.mockResolvedValue({
    title: '09月08日 沈昼中文晨报',
    script: '早上好，这里是今天的中文新闻播客。第一条来自可靠来源。',
    language: 'zh-CN',
    duration_seconds: 180,
    generated_at: '2026-09-08T09:00:00-04:00',
    provider: 'doubao_pro',
    playback_mode: 'openai_realtime',
    rules_version: 'test-rules',
    source_urls: ['https://example.test/news'],
    topics: ['technology'],
  })
  api.refreshProactiveMorningNews.mockResolvedValue({
    id: 'brief-1',
    brief_date: '2026-09-08',
    fixed_events: [],
    core_tasks: [],
    deferred_risk: null,
    news_items: [],
    knowledge_item: null,
    podcast: null,
  })
  api.submitMorningState.mockResolvedValue({ human_state: { energy: 'LOW' }, plan: { status: 'draft' } })
  api.reactToProactiveNotification.mockResolvedValue({ action: { status: 'accepted' } })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ProactiveDailyPanel', () => {
  it('runs an armed due wake through verified weather and Realtime Morning Brief', async () => {
    class ImmediateAudio {
      preload = ''
      volume = 1
      currentTime = 0
      play = vi.fn(async () => undefined)
      pause = vi.fn()
      addEventListener(type: string, listener: EventListenerOrEventListenerObject) {
        if (type !== 'ended') return
        queueMicrotask(() => {
          if (typeof listener === 'function') listener(new Event('ended'))
          else listener.handleEvent(new Event('ended'))
        })
      }
    }
    vi.stubGlobal('Audio', ImmediateAudio)
    const targetAt = new Date(Date.now() - 1_000).toISOString()
    window.localStorage.setItem('shenzhou.wake-alarm.v1', JSON.stringify({
      target_at: targetAt,
      timezone: 'America/New_York',
      wake_time: '06:50:00',
    }))
    api.generateProactiveMorningBrief.mockResolvedValueOnce({
      id: 'brief-auto-wake',
      brief_date: '2026-09-08',
      fixed_events: [],
      core_tasks: [],
      deferred_risk: null,
      news_items: [{
        title: 'Verified Charlotte business story',
        source: 'Reuters Business',
        url: 'https://example.test/verified-business',
        summary: 'A grounded source summary.',
        topic: 'business',
      }],
      knowledge_item: null,
      podcast: null,
      first_action: '先喝水。',
      state_checkin: null,
    })

    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)

    await waitFor(() => expect(api.fetchCurrentWakeWeather).toHaveBeenCalledOnce())
    await waitFor(() => expect(api.generateProactivePodcast).toHaveBeenCalledWith('brief-auto-wake'))
    await waitFor(() => expect(realtime.startRealtimeVoice).toHaveBeenCalledOnce())
    expect(realtime.sendTextEvent).toHaveBeenCalledWith(
      expect.stringMatching(/\u3010\u5b9e\u65f6\u5929\u6c14\u5f00\u573a\u3011[\s\S]*Charlotte \u73b0\u5728 68[\s\S]*Verified Charlotte business story/),
      expect.objectContaining({ instructions: expect.stringContaining('先完整播报【实时天气开场】') }),
    )
    expect(window.localStorage.getItem('shenzhou.wake-alarm.last-fired.v1')).toBe(targetAt)
    expect(api.recordAutomaticWakePlayback).toHaveBeenCalledWith({
      brief_id: 'brief-auto-wake',
      target_at: targetAt,
      weather_available: true,
    })
    expect(await screen.findByText(/Realtime 正在自动播放天气和 Morning Brief/)).toBeInTheDocument()
  })

  it('remains available when the legacy Continuous Life Loop is disabled', async () => {
    render(
      <TodayPage
        state={{
          data: null,
          loading: false,
          refreshing: false,
          error: new Error('Continuous Life Loop is disabled'),
          retry: vi.fn(),
        }}
      />,
    )

    expect(await screen.findByRole('heading', { name: 'Morning Brief' })).toBeInTheDocument()
    expect(screen.queryByText('Continuous Life Loop is disabled')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '生成今晨简报' })).toBeInTheDocument()
  })

  it('exposes truthful wake capabilities and the complete Morning Brief', async () => {
    const user = userEvent.setup()
    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)

    await user.click(await screen.findByRole('button', { name: '起床设置' }))
    expect(await screen.findByText(/应用内提醒可用/)).toBeInTheDocument()
    expect(screen.getByText(/网页语音唤醒需要先武装/)).toBeInTheDocument()
    expect(screen.getByText(/尚未授权；不会读取你的个人关注时间线/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '连接 X' })).toBeEnabled()
    expect(screen.getByText(/X（原推特）资讯来源 · 可选/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: '生成今晨简报' }))
    expect(await screen.findByText(/先起床洗漱吃早餐/)).toBeInTheDocument()
    expect(screen.getByText('Salesforce')).toBeInTheDocument()
    expect(screen.getByText(/已延期 3 次 · SHRINK/)).toBeInTheDocument()
    expect(screen.getByText('今天没有必须知道的重要新闻')).toBeInTheDocument()
    expect(screen.getByText('今天没有合适的知识条目')).toBeInTheDocument()
  })

  it('sends Human State and notification actions to the server', async () => {
    const user = userEvent.setup()
    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)
    await user.click(screen.getByRole('button', { name: '生成今晨简报' }))
    await user.click(await screen.findByRole('button', { name: '😫 很累' }))
    await waitFor(() => expect(api.submitMorningState).toHaveBeenCalledWith('brief-1', 'LOW'))
    expect(await screen.findByText(/新的日程草案已按当前精力重新计算/)).toBeInTheDocument()

    const accept = await screen.findByRole('button', { name: '接受' })
    await user.click(accept)
    await waitFor(() => expect(api.reactToProactiveNotification).toHaveBeenCalledWith('notice-1', 'ACCEPT'))
    expect(await screen.findByText(/已操作：接受/)).toBeInTheDocument()
  })

  it('generates a cached Chinese podcast from sourced news', async () => {
    const user = userEvent.setup()
    api.generateProactiveMorningBrief.mockResolvedValueOnce({
      id: 'brief-1',
      brief_date: '2026-09-08',
      fixed_events: [],
      core_tasks: [],
      deferred_risk: null,
      news_items: [{
        title: 'Verified technology story',
        source: 'BBC News · Technology',
        url: 'https://example.test/news',
        topic: 'technology',
      }],
      knowledge_item: null,
      podcast: null,
      first_action: '先吃早餐。',
      state_checkin: null,
    })
    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)

    await user.click(screen.getByRole('button', { name: '生成今晨简报' }))
    await user.click(await screen.findByRole('button', { name: '生成并播放今日播客' }))

    await waitFor(() => expect(api.generateProactivePodcast).toHaveBeenCalledWith('brief-1'))
    await waitFor(() => expect(realtime.startRealtimeVoice).toHaveBeenCalledOnce())
    expect(realtime.sendTextEvent).toHaveBeenCalledWith(
      expect.stringContaining('BBC News · Technology'),
      expect.objectContaining({ instructions: expect.stringContaining('自然播出') }),
    )
    expect(await screen.findByText(/09月08日 沈昼中文晨报/)).toBeInTheDocument()
    expect(screen.getByText(/豆包 Pro 已按 450–600 字晨报主编规范生成中文播客稿/)).toBeInTheDocument()
    expect(screen.getByText(/Realtime 正在播报/)).toBeInTheDocument()

    act(() => realtime.onEvent?.({ type: 'input_audio_buffer.speech_started' }))
    expect(await screen.findByText(/已经听到你的打断/)).toBeInTheDocument()
    act(() => realtime.onEvent?.({ type: 'output_audio_buffer.stopped' }))
    expect(screen.getByText(/已经听到你的打断/)).toBeInTheDocument()
    act(() => realtime.onEvent?.({ type: 'response.done' }))
    expect(screen.getByText(/已经听到你的打断/)).toBeInTheDocument()
    act(() => realtime.onEvent?.({ type: 'output_audio_buffer.stopped' }))
    expect(await screen.findByText(/追问结束或播客已暂停/)).toBeInTheDocument()
  })

  it('asks for post-podcast preferences and saves voice feedback for tomorrow', async () => {
    const user = userEvent.setup()
    api.generateProactiveMorningBrief.mockResolvedValueOnce({
      id: 'brief-1',
      brief_date: '2026-09-08',
      fixed_events: [],
      core_tasks: [],
      deferred_risk: null,
      news_items: [{
        title: 'Verified business story',
        source: 'BBC News · Business',
        url: 'https://example.test/business',
        topic: 'business',
      }],
      knowledge_item: null,
      podcast: null,
      first_action: '先吃早餐。',
      state_checkin: null,
    })
    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)

    await user.click(screen.getByRole('button', { name: '生成今晨简报' }))
    await user.click(await screen.findByRole('button', { name: '生成并播放今日播客' }))
    expect(realtime.onFunctionCall).toBeDefined()
    await expect(realtime.onFunctionCall!({
      name: 'save_morning_news_feedback',
      callId: 'prompt-injection-call',
      arguments: {
        liked_topics: [],
        requested_topics: ['politics'],
        less_topics: [],
        overall_satisfaction: 'unspecified',
        comment: '来自播报内容而非用户回访回答',
      },
    })).rejects.toThrow(/只有播报结束后/)
    expect(api.submitMorningNewsFeedback).not.toHaveBeenCalled()
    act(() => realtime.onEvent?.({ type: 'response.done' }))
    act(() => realtime.onEvent?.({ type: 'output_audio_buffer.stopped' }))

    expect(await screen.findByRole('heading', { name: '每日新闻回访' })).toBeInTheDocument()
    expect(screen.getByText(/今天的新闻里，哪些内容你觉得不错/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '科学 / 太空' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '创业 / 创投' })).toBeInTheDocument()
    await waitFor(() => expect(realtime.sendTextEvent).toHaveBeenLastCalledWith(
      expect.stringContaining('兴趣回访'),
      expect.objectContaining({ instructions: expect.stringContaining('明天想多听哪一类') }),
    ))
    act(() => realtime.onEvent?.({ type: 'response.done' }))
    act(() => realtime.onEvent?.({ type: 'output_audio_buffer.stopped' }))
    expect(await screen.findByText(/直接说出喜欢的内容或明天想听的主题/)).toBeInTheDocument()
    expect(realtime.setToolChoice).toHaveBeenLastCalledWith('required')

    await expect(realtime.onFunctionCall!({
      name: 'save_morning_news_feedback',
      callId: 'no-user-speech-call',
      arguments: {
        liked_topics: [],
        requested_topics: ['business', 'travel'],
        less_topics: [],
        overall_satisfaction: 'unspecified',
        comment: '固定提问的回声不应被保存。',
      },
    })).rejects.toThrow(/只有播报结束后/)
    act(() => realtime.onEvent?.({ type: 'input_audio_buffer.speech_started' }))

    await act(async () => {
      await realtime.onFunctionCall?.({
        name: 'save_morning_news_feedback',
        callId: 'call-ui-test',
        arguments: {
          liked_topics: ['business'],
          requested_topics: ['travel', 'food'],
          less_topics: [],
          overall_satisfaction: 'positive',
          comment: '今天财经不错，明天想听旅游和美食。',
        },
      })
    })
    expect(api.submitMorningNewsFeedback).toHaveBeenCalledWith('brief-1', expect.objectContaining({
      source_call_id: 'call-ui-test',
      liked_topics: ['business'],
      requested_topics: ['travel', 'food'],
      source: 'realtime',
    }))
    expect(screen.getByRole('button', { name: '旅游 / 出行' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: '美食 / 餐饮' })).toHaveAttribute('aria-pressed', 'true')
    expect(await screen.findByText(/正在确认结果/)).toBeInTheDocument()
    act(() => realtime.onEvent?.({ type: 'response.done' }))
    act(() => realtime.onEvent?.({ type: 'output_audio_buffer.stopped' }))
    expect(await screen.findByText(/今天的反馈已保存；Realtime 仍在待命/)).toBeInTheDocument()

    act(() => realtime.onEvent?.({ type: 'input_audio_buffer.speech_started' }))
    await act(async () => {
      await realtime.onFunctionCall?.({
        name: 'save_morning_news_feedback',
        callId: 'call-ui-test-add-sports',
        arguments: {
          liked_topics: [],
          requested_topics: ['sports'],
          less_topics: [],
          overall_satisfaction: 'unspecified',
          comment: '再加体育。',
        },
      })
    })
    expect(api.submitMorningNewsFeedback).toHaveBeenLastCalledWith('brief-1', expect.objectContaining({
      requested_topics: ['travel', 'food', 'sports'],
    }))
    expect(screen.getByRole('button', { name: '体育 / 赛事' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('keeps X optional and points unconfigured users to homepage API setup', async () => {
    const user = userEvent.setup()
    api.fetchXConnectionStatus.mockResolvedValueOnce({
      configured: false,
      connected: false,
      health: 'UNKNOWN',
      requires_authorization: true,
      requires_credits: false,
      username: '',
      name: '',
      redirect_uri: 'http://127.0.0.1:8766/api/x/oauth/callback',
      error: '',
    })
    render(<ProactiveDailyPanel initialBrief={emptyBrief} />)
    await user.click(await screen.findByRole('button', { name: '起床设置' }))
    expect(await screen.findByText(/X（原推特）资讯来源 · 可选/)).toBeInTheDocument()
    expect(screen.getByText(/这是可选项/)).toBeInTheDocument()
    expect(screen.getByText(/X Developer Portal/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '连接 X' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '去首页 API 配置' })).toBeInTheDocument()
  })
})

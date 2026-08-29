import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'

vi.mock('../lib/lifeApi', async (loadOriginal) => ({
  ...await loadOriginal<typeof import('../lib/lifeApi')>(),
  fetchSetupStatus: vi.fn(async () => ({
    groups: [],
    fields: [],
    x_guide: {
      optional: true,
      title: 'X（原推特）资讯来源是可选的',
      benefits: [],
      without_it: '',
      steps: [],
      where: '',
    },
    ready: { doubao: false, openai: false, x: false, brief: false, playback: false },
    restart_required_keys: [],
  })),
  fetchWakeConfiguration: vi.fn(async () => ({
    wake_enabled: false,
    wake_time: '06:50:00',
    timezone: 'America/New_York',
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    brief_enabled: true,
    news_enabled: true,
    knowledge_enabled: true,
    weather_enabled: true,
    weather_city: 'Charlotte',
  })),
  fetchProactiveCapabilities: vi.fn(async () => ({
    app_notification: true,
    push_notification: false,
    voice_playback: true,
    system_alarm: false,
  })),
  fetchProactiveNotifications: vi.fn(async () => []),
  fetchProactiveInterestProfile: vi.fn(async () => ({
    interest_topics: [],
    avoid_topics: [],
    priority_topics: [],
  })),
  fetchXConnectionStatus: vi.fn(async () => ({
    configured: false,
    connected: false,
    health: 'UNCONFIGURED',
    requires_authorization: false,
    requires_credits: false,
    username: '',
    name: '',
    redirect_uri: '',
    error: '',
  })),
}))

describe('App', () => {
  it('opens the Morning Brief without a login or register page', async () => {
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Morning Brief' })).toBeInTheDocument()
    expect(screen.getByText(/不用注册或登录/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '生成今晨简报' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /登录|注册|登陆/ })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/密码|用户名|账号/)).not.toBeInTheDocument()
  })
})

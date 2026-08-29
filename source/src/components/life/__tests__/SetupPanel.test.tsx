/** Setup form for provider keys that match `.env.example`. */

import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { SetupPanel } from '../SetupPanel'

const api = vi.hoisted(() => ({
  fetchSetupStatus: vi.fn(),
  saveSetupValues: vi.fn(),
}))

vi.mock('../../../lib/lifeApi', async (loadOriginal) => ({
  ...await loadOriginal<typeof import('../../../lib/lifeApi')>(),
  ...api,
}))

describe('SetupPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.fetchSetupStatus.mockResolvedValue({
      groups: [
        { id: 'doubao', title: '中文主编 · 豆包', summary: '写中文晨报' },
        { id: 'x', title: 'X（原推特）· 可选', summary: '可跳过' },
      ],
      fields: [
        {
          key: 'DOUBAO_API_KEY',
          label: '豆包 API Key',
          group: 'doubao',
          type: 'password',
          required: true,
          optional: false,
          help: '火山引擎密钥',
          placeholder: '',
          docs_url: 'https://console.volcengine.com/ark',
          options: [],
          min_value: null,
          max_value: null,
          step: null,
          secret: true,
          value: '',
          configured: false,
          masked: false,
        },
        {
          key: 'X_OAUTH2_CLIENT_ID',
          label: 'X OAuth 2.0 Client ID',
          group: 'x',
          type: 'text',
          required: false,
          optional: true,
          help: '可选',
          placeholder: '',
          docs_url: 'https://developer.x.com/en/portal/dashboard',
          options: [],
          min_value: null,
          max_value: null,
          step: null,
          secret: false,
          value: '',
          configured: false,
          masked: false,
        },
      ],
      x_guide: {
        optional: true,
        title: 'X（原推特）资讯来源是可选的',
        benefits: ['读取你自己关注的账号时间线'],
        without_it: '不配置 X 时继续使用 RSS、Bluesky 和 Hacker News。',
        steps: ['打开 X Developer Portal 创建 App'],
        where: '配置入口就在本页',
      },
      ready: { doubao: false, openai: false, x: false, brief: false, playback: false },
      restart_required_keys: ['NEURALPAL_BACKEND_PORT'],
    })
    api.saveSetupValues.mockImplementation(async (values) => ({
      ...(await api.fetchSetupStatus()),
      saved: true,
      ready: { doubao: Boolean(values.DOUBAO_API_KEY), openai: false, x: false, brief: true, playback: false },
      fields: [
        {
          ...(await api.fetchSetupStatus()).fields[0],
          configured: Boolean(values.DOUBAO_API_KEY),
          masked: Boolean(values.DOUBAO_API_KEY),
          value: values.DOUBAO_API_KEY ? '••••1234' : '',
        },
        (await api.fetchSetupStatus()).fields[1],
      ],
    }))
  })

  it('shows env-example fields and explains optional X setup', async () => {
    const user = userEvent.setup()
    render(<SetupPanel />)
    expect(await screen.findByRole('heading', { name: 'API 配置' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '展开配置' }))
    expect(screen.getByText(/X（原推特）资讯来源是可选的/)).toBeInTheDocument()
    expect(screen.getByText(/X Developer Portal/)).toBeInTheDocument()
    expect(screen.getByLabelText('豆包 API Key')).toBeInTheDocument()
    await user.type(screen.getByLabelText(/豆包 API Key/), 'secret-1234')
    await user.click(screen.getByRole('button', { name: '保存到本机 .env' }))
    await waitFor(() => expect(api.saveSetupValues).toHaveBeenCalledWith(expect.objectContaining({
      DOUBAO_API_KEY: 'secret-1234',
    })))
  })
})

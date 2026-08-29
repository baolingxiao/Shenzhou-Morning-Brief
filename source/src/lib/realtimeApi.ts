import { authHeaders } from './authSession'

export type RealtimeSessionResponse = {
  client_secret: string
  model: string
  voice: string
  expires_at: string
  session_id: string
  renew_after_seconds: number
}

export async function createRealtimeSession(input: {
  characterId: string
  sessionId: string
  mode?: string
}): Promise<RealtimeSessionResponse> {
  const response = await fetch('/api/realtime/session', {
    method: 'POST',
    headers: authHeaders({
      Accept: 'application/json',
      'Content-Type': 'application/json',
    }),
    body: JSON.stringify(input),
    cache: 'no-store',
  })
  const payload = await response.json().catch(() => null) as {
    detail?: string
    client_secret?: string
    model?: string
    voice?: string
    expires_at?: string
    session_id?: string
    renew_after_seconds?: number
  } | null
  if (!response.ok) {
    throw new Error(payload?.detail || `Realtime 会话创建失败 (${response.status})`)
  }
  if (!payload?.client_secret) {
    throw new Error('Realtime 未返回有效的临时密钥')
  }
  return {
    client_secret: payload.client_secret,
    model: payload.model || 'gpt-realtime-2.1',
    voice: payload.voice || 'marin',
    expires_at: payload.expires_at || '',
    session_id: payload.session_id || input.sessionId,
    renew_after_seconds: payload.renew_after_seconds || 3300,
  }
}

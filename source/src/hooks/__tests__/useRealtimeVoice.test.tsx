import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useRealtimeVoice } from '../useRealtimeVoice'

const realtimeApi = vi.hoisted(() => ({
  createRealtimeSession: vi.fn(),
}))

vi.mock('../../lib/realtimeApi', () => realtimeApi)

type FakeTrack = {
  enabled: boolean
  readyState: 'live'
  stop: ReturnType<typeof vi.fn>
}

class FakeDataChannel {
  readyState = 'open'
  onopen: (() => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  send = vi.fn()
  close = vi.fn()
}

class FakePeerConnection {
  static instances: FakePeerConnection[] = []
  connectionState: RTCPeerConnectionState = 'new'
  ontrack: ((event: RTCTrackEvent) => void) | null = null
  onconnectionstatechange: (() => void) | null = null
  dataChannel = new FakeDataChannel()
  addTrack = vi.fn()
  close = vi.fn()
  createDataChannel = vi.fn(() => this.dataChannel)
  createOffer = vi.fn(async () => ({ type: 'offer' as const, sdp: 'offer-sdp' }))
  setLocalDescription = vi.fn(async () => undefined)
  setRemoteDescription = vi.fn(async () => undefined)

  constructor() {
    FakePeerConnection.instances.push(this)
  }
}

describe('useRealtimeVoice', () => {
  let track: FakeTrack

  beforeEach(() => {
    vi.clearAllMocks()
    FakePeerConnection.instances = []
    track = { enabled: true, readyState: 'live', stop: vi.fn() }
    const stream = {
      getTracks: () => [track],
      getAudioTracks: () => [track],
    } as unknown as MediaStream
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn(async () => stream) },
    })
    vi.stubGlobal('RTCPeerConnection', FakePeerConnection)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('answer-sdp', { status: 200 })))
    realtimeApi.createRealtimeSession.mockResolvedValue({
      client_secret: 'ephemeral-secret',
      model: 'gpt-realtime-2.1',
      voice: 'alloy',
      expires_at: '2026-08-26T12:00:00Z',
      session_id: 'test-session',
      renew_after_seconds: 3300,
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('mutes the microphone without ending the persistent session', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({ enabled: true, sessionId: 'test-session' }),
    )

    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    await waitFor(() => expect(result.current.isActive).toBe(true))
    expect(result.current.isConnected).toBe(true)

    const pc = FakePeerConnection.instances[0]
    act(() => result.current.toggleMicrophone())
    expect(result.current.microphoneEnabled).toBe(false)
    expect(track.enabled).toBe(false)
    expect(result.current.isActive).toBe(true)
    expect(pc.close).not.toHaveBeenCalled()

    act(() => result.current.toggleMicrophone())
    expect(track.enabled).toBe(true)
    expect(pc.close).not.toHaveBeenCalled()

    act(() => result.current.stopRealtimeVoice())
    expect(result.current.isActive).toBe(false)
    expect(pc.close).toHaveBeenCalledOnce()
    expect(track.stop).toHaveBeenCalledOnce()
    unmount()
  })

  it('cancels speech and clears unplayed WebRTC audio when interrupted', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({ enabled: true, sessionId: 'test-session' }),
    )

    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    const channel = FakePeerConnection.instances[0].dataChannel

    act(() => channel.onmessage?.({ data: JSON.stringify({ type: 'response.created' }) } as MessageEvent))
    act(() => result.current.interrupt())

    const sentTypes = channel.send.mock.calls.map(([raw]) => JSON.parse(String(raw)).type)
    expect(sentTypes).toEqual(['response.cancel', 'output_audio_buffer.clear'])
    expect(result.current.status).toBe('listening')

    channel.send.mockClear()
    act(() => channel.onmessage?.({ data: JSON.stringify({ type: 'response.done' }) } as MessageEvent))
    act(() => result.current.interrupt())
    expect(channel.send.mock.calls.map(([raw]) => JSON.parse(String(raw)).type))
      .toEqual(['output_audio_buffer.clear'])
    unmount()
  })

  it('queues an audio response until the podcast Realtime data channel opens', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({
        enabled: true,
        sessionId: 'test-session',
        mode: 'podcast_narration',
      }),
    )

    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    const channel = FakePeerConnection.instances[0].dataChannel
    channel.readyState = 'connecting'

    act(() => result.current.sendTextEvent('晨报来源和播客稿', {
      instructions: '自然播出，不增加事实。',
    }))
    expect(channel.send).not.toHaveBeenCalled()

    channel.readyState = 'open'
    act(() => channel.onopen?.())

    expect(realtimeApi.createRealtimeSession).toHaveBeenCalledWith(expect.objectContaining({
      mode: 'podcast_narration',
    }))
    const events = channel.send.mock.calls.map(([raw]) => JSON.parse(String(raw)))
    expect(events.map((event) => event.type)).toEqual([
      'conversation.item.create',
      'response.create',
    ])
    expect(events[1].response).toEqual({
      output_modalities: ['audio'],
      instructions: '自然播出，不增加事实。',
    })
    unmount()
  })

  it('can require the receipt-producing feedback tool for the survey turn', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({ enabled: true, sessionId: 'test-session', mode: 'podcast_narration' }),
    )
    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    const channel = FakePeerConnection.instances[0].dataChannel

    act(() => result.current.setToolChoice('required'))

    expect(JSON.parse(String(channel.send.mock.calls.at(-1)?.[0]))).toEqual({
      type: 'session.update',
      session: { type: 'realtime', tool_choice: 'required' },
    })
    unmount()
  })

  it('executes a Realtime feedback function once and returns its authoritative result', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const onFunctionCall = vi.fn(async () => ({ saved: true, requested_topics: ['travel'] }))
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({
        enabled: true,
        sessionId: 'test-session',
        mode: 'podcast_narration',
        onFunctionCall,
      }),
    )

    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    const channel = FakePeerConnection.instances[0].dataChannel
    const functionEvent = {
      type: 'response.function_call_arguments.done',
      name: 'save_morning_news_feedback',
      call_id: 'call-feedback-1',
      arguments: JSON.stringify({
        liked_topics: ['business'],
        requested_topics: ['travel'],
        less_topics: [],
        overall_satisfaction: 'positive',
        comment: '明天想听旅游。',
      }),
    }

    await act(async () => {
      channel.onmessage?.({ data: JSON.stringify(functionEvent) } as MessageEvent)
      await Promise.resolve()
    })
    await waitFor(() => expect(onFunctionCall).toHaveBeenCalledOnce())
    await waitFor(() => expect(channel.send).toHaveBeenCalledTimes(2))
    const sent = channel.send.mock.calls.map(([raw]) => JSON.parse(String(raw)))
    expect(sent[0]).toMatchObject({
      type: 'conversation.item.create',
      item: { type: 'function_call_output', call_id: 'call-feedback-1' },
    })
    expect(JSON.parse(sent[0].item.output)).toMatchObject({ result: 'SUCCESS', saved: true })
    expect(sent[1]).toMatchObject({
      type: 'response.create',
      response: { output_modalities: ['audio'], tool_choice: 'none' },
    })

    await act(async () => {
      channel.onmessage?.({ data: JSON.stringify(functionEvent) } as MessageEvent)
      await Promise.resolve()
    })
    expect(onFunctionCall).toHaveBeenCalledOnce()
    expect(channel.send).toHaveBeenCalledTimes(2)
    unmount()
  })

  it('returns FAILED to Realtime instead of claiming unsaved feedback succeeded', async () => {
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
    const { result, unmount } = renderHook(() =>
      useRealtimeVoice({
        enabled: true,
        sessionId: 'test-session',
        mode: 'podcast_narration',
        onFunctionCall: vi.fn(async () => { throw new Error('database unavailable') }),
      }),
    )
    await act(async () => {
      await result.current.startRealtimeVoice()
    })
    const channel = FakePeerConnection.instances[0].dataChannel
    await act(async () => {
      channel.onmessage?.({ data: JSON.stringify({
        type: 'response.output_item.done',
        item: {
          type: 'function_call',
          name: 'save_morning_news_feedback',
          call_id: 'call-failed',
          arguments: '{"liked_topics":[],"requested_topics":["food"],"less_topics":[],"overall_satisfaction":"unspecified","comment":"明天美食"}',
        },
      }) } as MessageEvent)
      await Promise.resolve()
    })
    await waitFor(() => expect(channel.send).toHaveBeenCalledTimes(2))
    const output = JSON.parse(JSON.parse(String(channel.send.mock.calls[0][0])).item.output)
    expect(output).toEqual({ result: 'FAILED', error: 'database unavailable' })
    unmount()
  })
})

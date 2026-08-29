/**
 * @fileoverview Coordinates the persistent OpenAI Realtime WebRTC lifecycle.
 * The logical session can stay on while its hourly transport is renewed, and
 * microphone capture can be muted without ending that logical session.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { createRealtimeSession } from '../lib/realtimeApi'
import { OPENAI_REALTIME_CALLS_URL } from '../lib/realtimeConfig'
import { DEFAULT_CHARACTER_ID } from '../lib/characterConfig'

export type RealtimeVoiceStatus =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'listening'
  | 'speaking'
  | 'error'

export type RealtimeVoiceMode = 'voice_chat' | 'podcast_narration'

export type RealtimeServerEvent = {
  type?: string
  error?: { message?: string }
  [key: string]: unknown
}

export type RealtimeFunctionCall = {
  name: string
  callId: string
  arguments: Record<string, unknown>
}

export type RealtimeToolChoice = 'none' | 'auto' | 'required'

type UseRealtimeVoiceOptions = {
  enabled: boolean
  sessionId: string
  characterId?: string
  mode?: RealtimeVoiceMode
  onError?: (message: string) => void
  onEvent?: (event: RealtimeServerEvent) => void
  onFunctionCall?: (call: RealtimeFunctionCall) => Promise<Record<string, unknown>>
}

type SendTextOptions = {
  instructions?: string
}

const DEFAULT_RENEW_AFTER_SECONDS = 55 * 60
const RECONNECT_DELAY_MS = 1_500

function log(message: string, extra?: unknown) {
  if (extra !== undefined) {
    console.log(`[RealtimeVoice] ${message}`, extra)
  } else {
    console.log(`[RealtimeVoice] ${message}`)
  }
}

function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((track) => track.stop())
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null
}

function functionCallFromEvent(event: RealtimeServerEvent): RealtimeFunctionCall | null {
  const eventRecord = event as Record<string, unknown>
  const item = record(eventRecord.item)
  const source = item?.type === 'function_call' ? item : eventRecord
  const name = typeof source.name === 'string' ? source.name : ''
  const callId = typeof source.call_id === 'string' ? source.call_id : ''
  const rawArguments = typeof source.arguments === 'string' ? source.arguments : ''
  if (!name || !callId || !rawArguments) return null
  try {
    const parsed = JSON.parse(rawArguments)
    const args = record(parsed)
    return args ? { name, callId, arguments: args } : null
  } catch {
    return null
  }
}

export function useRealtimeVoice({
  enabled,
  sessionId,
  characterId = DEFAULT_CHARACTER_ID,
  mode = 'voice_chat',
  onError,
  onEvent,
  onFunctionCall,
}: UseRealtimeVoiceOptions) {
  const [status, setStatus] = useState<RealtimeVoiceStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [isActive, setIsActive] = useState(false)
  const [microphoneEnabled, setMicrophoneEnabled] = useState(true)

  const pcRef = useRef<RTCPeerConnection | null>(null)
  const dcRef = useRef<RTCDataChannel | null>(null)
  const micStreamRef = useRef<MediaStream | null>(null)
  const audioElRef = useRef<HTMLAudioElement | null>(null)
  const desiredActiveRef = useRef(false)
  const microphoneEnabledRef = useRef(true)
  const connectingRef = useRef(false)
  const connectionGenerationRef = useRef(0)
  const reconnectTimerRef = useRef<number | null>(null)
  const renewTimerRef = useRef<number | null>(null)
  const pendingEventsRef = useRef<Record<string, unknown>[]>([])
  const responseActiveRef = useRef(false)
  const handledFunctionCallsRef = useRef(new Set<string>())
  const connectTransportRef = useRef<() => Promise<boolean>>(async () => false)
  const scheduleReconnectRef = useRef<(delayMs?: number) => void>(() => undefined)

  const clearTimer = useCallback((ref: { current: number | null }) => {
    if (ref.current !== null) {
      window.clearTimeout(ref.current)
      ref.current = null
    }
  }, [])

  const reportError = useCallback(
    (message: string) => {
      log('error', message)
      setError(message)
      setStatus('error')
      onError?.(message)
    },
    [onError],
  )

  const destroyTransport = useCallback(() => {
    const dc = dcRef.current
    if (dc) {
      dc.onopen = null
      dc.onmessage = null
      dc.onclose = null
      dc.onerror = null
      dc.close()
      dcRef.current = null
    }

    const pc = pcRef.current
    if (pc) {
      pc.ontrack = null
      pc.onconnectionstatechange = null
      pc.close()
      pcRef.current = null
    }

    if (audioElRef.current) {
      audioElRef.current.pause()
      audioElRef.current.srcObject = null
      audioElRef.current.remove()
      audioElRef.current = null
    }
  }, [])

  const ensureMicrophone = useCallback(async () => {
    const current = micStreamRef.current
    const hasLiveTrack = current?.getAudioTracks().some((track) => track.readyState === 'live')
    if (current && hasLiveTrack) {
      current.getAudioTracks().forEach((track) => {
        track.enabled = microphoneEnabledRef.current
      })
      return current
    }

    stopStream(current)
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    })
    stream.getAudioTracks().forEach((track) => {
      track.enabled = microphoneEnabledRef.current
    })
    micStreamRef.current = stream
    return stream
  }, [])

  const sendEvent = useCallback((
    event: Record<string, unknown>,
    { queueIfConnecting = true }: { queueIfConnecting?: boolean } = {},
  ) => {
    const dc = dcRef.current
    if (dc?.readyState === 'open') {
      dc.send(JSON.stringify(event))
      return true
    }
    if (queueIfConnecting && desiredActiveRef.current) {
      pendingEventsRef.current.push(event)
      return true
    }
    return false
  }, [])

  const executeFunctionCall = useCallback(async (call: RealtimeFunctionCall) => {
    if (handledFunctionCallsRef.current.has(call.callId)) return
    handledFunctionCallsRef.current.add(call.callId)
    let output: Record<string, unknown>
    try {
      if (!onFunctionCall) throw new Error('客户端没有注册该保存动作')
      const result = await onFunctionCall(call)
      output = { result: 'SUCCESS', ...result }
    } catch (reason) {
      output = {
        result: 'FAILED',
        error: reason instanceof Error ? reason.message : '偏好保存失败',
      }
    }
    sendEvent({
      type: 'conversation.item.create',
      item: {
        type: 'function_call_output',
        call_id: call.callId,
        output: JSON.stringify(output),
      },
    }, { queueIfConnecting: false })
    sendEvent({
      type: 'response.create',
      response: {
        output_modalities: ['audio'],
        tool_choice: 'none',
        instructions: (
          '只根据刚收到的函数结果用一句自然中文回应。result 为 SUCCESS 时，简短确认偏好已保存并会影响明天选题；'
          + 'result 为 FAILED 时明确说没有保存成功。不要编造保存状态，不要再次提问。'
        ),
      },
    }, { queueIfConnecting: false })
  }, [onFunctionCall, sendEvent])

  const handleServerEvent = useCallback(
    (raw: string, generation: number) => {
      if (generation !== connectionGenerationRef.current || !desiredActiveRef.current) return

      let event: RealtimeServerEvent
      try {
        event = JSON.parse(raw) as RealtimeServerEvent
      } catch {
        return
      }

      const eventType = event.type ?? ''
      if (
        eventType === 'response.function_call_arguments.done'
        || eventType === 'response.output_item.done'
      ) {
        const call = functionCallFromEvent(event)
        if (call) void executeFunctionCall(call)
      }
      if (eventType === 'response.created') responseActiveRef.current = true
      else if (
        eventType === 'response.done' ||
        eventType === 'response.cancelled' ||
        eventType === 'error'
      ) responseActiveRef.current = false
      onEvent?.(event)
      if (eventType === 'session.created' || eventType === 'session.updated') {
        setError(null)
        setStatus('listening')
      } else if (
        eventType === 'response.output_audio.delta' ||
        eventType === 'response.audio.delta' ||
        eventType === 'output_audio_buffer.started'
      ) {
        setStatus('speaking')
      } else if (
        eventType === 'response.done' ||
        eventType === 'response.cancelled' ||
        eventType === 'input_audio_buffer.speech_started' ||
        eventType === 'output_audio_buffer.stopped'
      ) {
        setStatus('listening')
      } else if (eventType === 'error') {
        reportError(event.error?.message || 'Realtime 服务端错误')
      }
    },
    [executeFunctionCall, onEvent, reportError],
  )

  const scheduleReconnect = useCallback(
    (delayMs = RECONNECT_DELAY_MS) => {
      clearTimer(reconnectTimerRef)
      if (!desiredActiveRef.current) return
      reconnectTimerRef.current = window.setTimeout(() => {
        reconnectTimerRef.current = null
        void connectTransportRef.current()
      }, delayMs)
    },
    [clearTimer],
  )
  scheduleReconnectRef.current = scheduleReconnect

  const connectTransport = useCallback(async () => {
    if (!desiredActiveRef.current || connectingRef.current) return false

    connectingRef.current = true
    const generation = connectionGenerationRef.current + 1
    connectionGenerationRef.current = generation
    clearTimer(reconnectTimerRef)
    clearTimer(renewTimerRef)
    destroyTransport()
    setStatus('connecting')

    try {
      log('creating session')
      const [session, micStream] = await Promise.all([
        createRealtimeSession({
          characterId,
          sessionId,
          mode,
        }),
        ensureMicrophone(),
      ])
      if (!desiredActiveRef.current || generation !== connectionGenerationRef.current) {
        if (!desiredActiveRef.current) {
          stopStream(micStream)
          if (micStreamRef.current === micStream) micStreamRef.current = null
        }
        return false
      }

      const pc = new RTCPeerConnection()
      pcRef.current = pc

      const audioEl = document.createElement('audio')
      audioEl.autoplay = true
      audioEl.setAttribute('playsinline', 'true')
      document.body.appendChild(audioEl)
      audioElRef.current = audioEl

      pc.ontrack = (event) => {
        if (generation !== connectionGenerationRef.current) return
        const stream = event.streams[0]
        if (stream && audioElRef.current) {
          audioElRef.current.srcObject = stream
          void audioElRef.current.play().catch(() => {
            reportError('浏览器阻止自动播放，请点击页面后重试')
          })
        }
      }

      pc.onconnectionstatechange = () => {
        if (generation !== connectionGenerationRef.current || !desiredActiveRef.current) return
        const connectionState = pc.connectionState
        if (connectionState === 'connected') {
          log('connected')
          setError(null)
          setStatus('connected')
        } else if (connectionState === 'failed' || connectionState === 'disconnected') {
          log(`connection ${connectionState}; scheduling reconnect`)
          setStatus('connecting')
          scheduleReconnectRef.current()
        }
      }

      micStream.getTracks().forEach((track) => pc.addTrack(track, micStream))

      const dc = pc.createDataChannel('oai-events')
      dcRef.current = dc
      dc.onopen = () => {
        log('data channel open')
        const pending = pendingEventsRef.current.splice(0)
        pending.forEach((event) => dc.send(JSON.stringify(event)))
      }
      dc.onmessage = (event) => handleServerEvent(String(event.data), generation)
      dc.onerror = () => {
        if (generation === connectionGenerationRef.current && desiredActiveRef.current) {
          scheduleReconnectRef.current()
        }
      }

      const offer = await pc.createOffer()
      await pc.setLocalDescription(offer)

      const sdpResponse = await fetch(OPENAI_REALTIME_CALLS_URL, {
        method: 'POST',
        body: offer.sdp,
        headers: {
          Authorization: `Bearer ${session.client_secret}`,
          'Content-Type': 'application/sdp',
        },
      })

      if (!sdpResponse.ok) {
        const detail = await sdpResponse.text()
        throw new Error(detail || `WebRTC SDP 交换失败 (${sdpResponse.status})`)
      }

      const answerSdp = await sdpResponse.text()
      if (!desiredActiveRef.current || generation !== connectionGenerationRef.current) return false
      await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp })
      setError(null)
      setStatus('listening')

      const renewAfterSeconds = Math.max(
        300,
        Math.min(session.renew_after_seconds || DEFAULT_RENEW_AFTER_SECONDS, 59 * 60),
      )
      renewTimerRef.current = window.setTimeout(() => {
        renewTimerRef.current = null
        if (!desiredActiveRef.current) return
        log('renewing long-running session')
        void connectTransportRef.current()
      }, renewAfterSeconds * 1_000)
      return true
    } catch (err) {
      if (!desiredActiveRef.current || generation !== connectionGenerationRef.current) return false
      destroyTransport()
      const message = err instanceof Error ? err.message : 'Realtime 语音连接失败'
      if (message.includes('Permission') || message.includes('NotAllowed')) {
        desiredActiveRef.current = false
        setIsActive(false)
        stopStream(micStreamRef.current)
        micStreamRef.current = null
        reportError('麦克风权限被拒绝，请在浏览器设置中允许麦克风')
      } else {
        reportError(`${message}，正在自动重连`)
        scheduleReconnectRef.current()
      }
      return false
    } finally {
      connectingRef.current = false
    }
  }, [
    characterId,
    clearTimer,
    destroyTransport,
    ensureMicrophone,
    handleServerEvent,
    mode,
    reportError,
    sessionId,
  ])
  connectTransportRef.current = connectTransport

  const stopRealtimeVoice = useCallback(() => {
    log('stopped')
    desiredActiveRef.current = false
    connectingRef.current = false
    connectionGenerationRef.current += 1
    clearTimer(reconnectTimerRef)
    clearTimer(renewTimerRef)
    destroyTransport()
    pendingEventsRef.current = []
    responseActiveRef.current = false
    handledFunctionCallsRef.current.clear()
    stopStream(micStreamRef.current)
    micStreamRef.current = null
    microphoneEnabledRef.current = true
    setMicrophoneEnabled(true)
    setIsActive(false)
    setStatus('idle')
    setError(null)
  }, [clearTimer, destroyTransport])

  const startRealtimeVoice = useCallback(async () => {
    if (!enabled) return false
    if (desiredActiveRef.current) return true
    desiredActiveRef.current = true
    microphoneEnabledRef.current = true
    setMicrophoneEnabled(true)
    setIsActive(true)
    setError(null)
    return connectTransportRef.current()
  }, [enabled])

  const toggleMicrophone = useCallback(() => {
    if (!desiredActiveRef.current) return
    const next = !microphoneEnabledRef.current
    microphoneEnabledRef.current = next
    micStreamRef.current?.getAudioTracks().forEach((track) => {
      track.enabled = next
    })
    setMicrophoneEnabled(next)
    log(next ? 'microphone resumed' : 'microphone muted')
  }, [])

  const interrupt = useCallback(() => {
    log('interrupted')
    // response.cancel is valid only while the model is still generating. Audio
    // may remain in WebRTC's playout buffer after response.done, so clear that
    // buffer without sending a guaranteed-to-fail cancellation.
    if (responseActiveRef.current) {
      sendEvent({ type: 'response.cancel' }, { queueIfConnecting: false })
      responseActiveRef.current = false
    }
    // For WebRTC, clearing the server-managed output buffer also removes the
    // unplayed audio from conversation state. This prevents a correction from
    // inheriting words the user never actually heard.
    sendEvent({ type: 'output_audio_buffer.clear' }, { queueIfConnecting: false })
    setStatus('listening')
  }, [sendEvent])

  const sendTextEvent = useCallback(
    (text: string, options: SendTextOptions = {}) => {
      const content = text.trim()
      if (!content) return
      sendEvent({
        type: 'conversation.item.create',
        item: {
          type: 'message',
          role: 'user',
          content: [{ type: 'input_text', text: content }],
        },
      })
      sendEvent({
        type: 'response.create',
        response: {
          output_modalities: ['audio'],
          ...(options.instructions ? { instructions: options.instructions } : {}),
        },
      })
    },
    [sendEvent],
  )

  const setToolChoice = useCallback((choice: RealtimeToolChoice) => {
    return sendEvent({
      type: 'session.update',
      session: { type: 'realtime', tool_choice: choice },
    })
  }, [sendEvent])

  useEffect(() => {
    if (!enabled && desiredActiveRef.current) {
      stopRealtimeVoice()
    }
  }, [enabled, stopRealtimeVoice])

  useEffect(() => () => stopRealtimeVoice(), [stopRealtimeVoice])

  const isConnected =
    status === 'connected' || status === 'listening' || status === 'speaking'

  return {
    status,
    isActive,
    isConnected,
    isSpeaking: status === 'speaking',
    microphoneEnabled,
    error,
    startRealtimeVoice,
    stopRealtimeVoice,
    toggleMicrophone,
    interrupt,
    sendTextEvent,
    setToolChoice,
  }
}

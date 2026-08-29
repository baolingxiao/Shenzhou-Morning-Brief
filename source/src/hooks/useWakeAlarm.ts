/** Browser-side armed wake timer. The backend remains authoritative for brief data. */

import { useCallback, useEffect, useRef, useState } from 'react'
import type { WakeConfiguration } from '../lib/lifeApi'

const STORAGE_KEY = 'shenzhou.wake-alarm.v1'
const FIRED_KEY = 'shenzhou.wake-alarm.last-fired.v1'
const WAKE_AUDIO = '/audio/wakeup.m4a'
const DUE_WINDOW_MS = 15 * 60 * 1000
const RETRY_DELAY_MS = 60 * 1000
const MAX_ATTEMPTS = 3

export type WakeAlarmStatus = 'idle' | 'armed' | 'ringing' | 'starting' | 'complete' | 'failed'

type StoredAlarm = {
  target_at: string
  timezone: string
  wake_time: string
}

export type DueWakeAlarm = {
  targetAt: string
}

function weekdayMondayZero(value: Date): number {
  return (value.getDay() + 6) % 7
}

export function computeNextWakeAt(config: WakeConfiguration, now = new Date()): Date {
  const resolvedTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone
  if (resolvedTimezone && resolvedTimezone !== config.timezone) {
    throw new Error(`电脑时区是 ${resolvedTimezone}，与唤醒设置 ${config.timezone} 不一致`)
  }
  const [hourText, minuteText] = config.wake_time.slice(0, 5).split(':')
  const hour = Number(hourText)
  const minute = Number(minuteText)
  if (!Number.isInteger(hour) || !Number.isInteger(minute)) throw new Error('唤醒时间无效')
  for (let offset = 0; offset <= 7; offset += 1) {
    const candidate = new Date(now)
    candidate.setDate(now.getDate() + offset)
    candidate.setHours(hour, minute, 0, 0)
    if (candidate.getTime() <= now.getTime() + 1_000) continue
    if (config.weekdays.includes(weekdayMondayZero(candidate))) return candidate
  }
  throw new Error('没有选择任何可用的唤醒日期')
}

function loadStoredAlarm(): StoredAlarm | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const value = JSON.parse(raw) as Partial<StoredAlarm>
    if (!value.target_at || !value.timezone || !value.wake_time) return null
    return value as StoredAlarm
  } catch {
    return null
  }
}

async function unlockWakeAudio(): Promise<void> {
  const audio = new Audio(WAKE_AUDIO)
  audio.preload = 'auto'
  audio.volume = 0.18
  await audio.play()
  await new Promise((resolve) => window.setTimeout(resolve, 450))
  audio.pause()
  audio.currentTime = 0

  const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  stream.getTracks().forEach((track) => track.stop())
}

async function playWakeAudio(): Promise<void> {
  const audio = new Audio(WAKE_AUDIO)
  audio.preload = 'auto'
  audio.volume = 1
  await audio.play()
  await new Promise<void>((resolve) => {
    const finish = () => resolve()
    audio.addEventListener('ended', finish, { once: true })
    audio.addEventListener('error', finish, { once: true })
    window.setTimeout(finish, 15_000)
  })
}

export function useWakeAlarm({
  config,
  onWake,
}: {
  config: WakeConfiguration | null
  onWake: (alarm: DueWakeAlarm) => Promise<void>
}) {
  const [stored, setStored] = useState<StoredAlarm | null>(() => loadStoredAlarm())
  const [status, setStatus] = useState<WakeAlarmStatus>(() => stored ? 'armed' : 'idle')
  const [error, setError] = useState('')
  const onWakeRef = useRef(onWake)
  const runningRef = useRef(false)
  const attemptRef = useRef(0)
  const retryAtRef = useRef(0)
  onWakeRef.current = onWake

  const disarm = useCallback(() => {
    window.localStorage.removeItem(STORAGE_KEY)
    setStored(null)
    setStatus('idle')
    setError('')
    attemptRef.current = 0
    retryAtRef.current = 0
  }, [])

  const arm = useCallback(async () => {
    if (!config?.wake_enabled) throw new Error('请先开启“自动起床提醒”并保存')
    const target = computeNextWakeAt(config)
    await unlockWakeAudio()
    const value: StoredAlarm = {
      target_at: target.toISOString(),
      timezone: config.timezone,
      wake_time: config.wake_time,
    }
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(value))
    setStored(value)
    setStatus('armed')
    setError('')
    attemptRef.current = 0
    retryAtRef.current = 0
    return target
  }, [config])

  const testNow = useCallback(async () => {
    if (!config?.wake_enabled) throw new Error('请先开启“自动起床提醒”并保存')
    setError('')
    try {
      setStatus('ringing')
      await playWakeAudio()
      setStatus('starting')
      await onWakeRef.current({ targetAt: new Date().toISOString() })
      setStatus(stored ? 'armed' : 'complete')
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : '自动唤醒预演失败'
      setError(message)
      setStatus(stored ? 'armed' : 'failed')
      throw reason
    }
  }, [config, stored])

  useEffect(() => {
    if (!stored) return
    const tick = async () => {
      if (runningRef.current) return
      const target = new Date(stored.target_at).getTime()
      const now = Date.now()
      if (!Number.isFinite(target)) {
        disarm()
        return
      }
      if (now < target || now < retryAtRef.current) return
      if (now > target + DUE_WINDOW_MS) {
        setStatus('failed')
        setError('唤醒页面错过了 15 分钟执行窗口，没有冒充已播放。')
        window.localStorage.removeItem(STORAGE_KEY)
        setStored(null)
        return
      }
      if (window.localStorage.getItem(FIRED_KEY) === stored.target_at) {
        window.localStorage.removeItem(STORAGE_KEY)
        setStored(null)
        setStatus('complete')
        return
      }
      runningRef.current = true
      attemptRef.current += 1
      setError('')
      try {
        setStatus('ringing')
        await playWakeAudio()
        setStatus('starting')
        await onWakeRef.current({ targetAt: stored.target_at })
        window.localStorage.setItem(FIRED_KEY, stored.target_at)
        window.localStorage.removeItem(STORAGE_KEY)
        setStored(null)
        setStatus('complete')
      } catch (reason) {
        const message = reason instanceof Error ? reason.message : '自动晨报启动失败'
        setError(`${message}（第 ${attemptRef.current}/${MAX_ATTEMPTS} 次）`)
        if (attemptRef.current >= MAX_ATTEMPTS) {
          setStatus('failed')
          window.localStorage.removeItem(STORAGE_KEY)
          setStored(null)
        } else {
          setStatus('armed')
          retryAtRef.current = Date.now() + RETRY_DELAY_MS
        }
      } finally {
        runningRef.current = false
      }
    }
    void tick()
    const timer = window.setInterval(() => void tick(), 5_000)
    return () => window.clearInterval(timer)
  }, [disarm, stored])

  return {
    armed: Boolean(stored),
    targetAt: stored?.target_at || null,
    status,
    error,
    arm,
    testNow,
    disarm,
  }
}

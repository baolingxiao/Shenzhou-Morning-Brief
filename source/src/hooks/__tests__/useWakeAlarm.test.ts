import { describe, expect, it } from 'vitest'
import type { WakeConfiguration } from '../../lib/lifeApi'
import { computeNextWakeAt } from '../useWakeAlarm'

function wakeConfig(overrides: Partial<WakeConfiguration> = {}): WakeConfiguration {
  return {
    wake_enabled: true,
    wake_time: '06:50:00',
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    brief_enabled: true,
    news_enabled: true,
    knowledge_enabled: true,
    weather_enabled: true,
    weather_city: 'Charlotte',
    ...overrides,
  }
}

describe('computeNextWakeAt', () => {
  it('selects tomorrow when today\'s wake time has passed', () => {
    const now = new Date(2026, 7, 29, 8, 0, 0)
    const result = computeNextWakeAt(wakeConfig(), now)
    expect(result.getFullYear()).toBe(2026)
    expect(result.getMonth()).toBe(7)
    expect(result.getDate()).toBe(30)
    expect(result.getHours()).toBe(6)
    expect(result.getMinutes()).toBe(50)
  })

  it('rejects a browser timezone mismatch instead of silently firing at the wrong time', () => {
    const local = Intl.DateTimeFormat().resolvedOptions().timeZone
    const mismatch = local === 'America/New_York' ? 'Asia/Shanghai' : 'America/New_York'
    expect(() => computeNextWakeAt(wakeConfig({ timezone: mismatch })))
      .toThrow(/\u7535\u8111\u65f6\u533a/)
  })

  it('skips weekdays that were not selected', () => {
    const now = new Date(2026, 7, 29, 8, 0, 0)
    const mondayOnly = computeNextWakeAt(wakeConfig({ weekdays: [0] }), now)
    expect(mondayOnly.getDay()).toBe(1)
    expect(mondayOnly.getHours()).toBe(6)
    expect(mondayOnly.getMinutes()).toBe(50)
  })
})

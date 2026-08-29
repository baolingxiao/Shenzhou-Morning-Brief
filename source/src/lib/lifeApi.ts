/**
 * @fileoverview Defines frontend API contracts and transport helpers for life.
 * Architectural boundary: Centralizes request and response mapping without owning React rendering or server-side policy.
 */

import { authHeaders } from './authSession'
import { NEWS_TOPIC_VALUES, type ProactiveNewsTopic } from './newsTopics'

const API_V1_BASE = '/api/v1'

export type Sensitivity = 'public' | 'personal' | 'sensitive' | 'restricted' | string

export type SourceReference = {
  id?: string
  source_type?: string
  source_id?: string
  observed_at?: string
  label?: string
  confidence?: number
  sensitivity?: Sensitivity
}

export type ScheduleSummary = {
  date?: string
  active_task_count?: number
  deadline_count?: number
  open_loop_follow_up_count?: number
  source?: SourceReference | string | null
}

export type ProjectionRecord = {
  id: string
  title?: string
  content?: string
  description?: string
  summary?: string
  key?: string
  correction_text?: string
  previous_interpretation?: string
  corrected_interpretation?: string
  memory_type?: string
  category?: string
  status?: string
  priority?: number | string
  progress?: number
  due_at?: string | null
  target_date?: string | null
  follow_up_at?: string | null
  next_action?: string | null
  waiting_for?: string | null
  resolution_criteria?: string | null
  goal_id?: string | null
  project_id?: string | null
  related_goal_id?: string | null
  related_project_id?: string | null
  current_phase?: string | null
  next_milestone?: string | null
  risk_level?: string | null
  success_criteria?: string | null
  source_reference_id?: string | null
  source?: SourceReference | string | null
  sources?: SourceReference[]
  confidence?: number | null
  sensitivity?: Sensitivity | null
  user_verified?: boolean | null
  evidence_kind?: 'user_asserted' | 'observed' | 'inferred' | 'corrected' | string | null
  verification_status?: string | null
  inference_model?: string | null
  created_at?: string
  updated_at?: string
  observed_at?: string
  first_observed_at?: string
  last_confirmed_at?: string
  value?: unknown
}

export type DailyBrief = {
  id: string
  owner_id?: string
  date?: string
  brief_date: string
  generated_at?: string
  as_of_event_id?: string | null
  summary?: string
  today: {
    tasks: ProjectionRecord[]
  }
  missions: {
    goals: ProjectionRecord[]
    projects: ProjectionRecord[]
  }
  open_loops: ProjectionRecord[]
  risks: ProjectionRecord[]
  sources: SourceReference[]
  top_priorities: ProjectionRecord[]
  goal_next_actions: ProjectionRecord[]
  waiting_external: ProjectionRecord[]
  tomorrow_conflicts: ProjectionRecord[]
  recent_changes: ProjectionRecord[]
  schedule_summary?: ScheduleSummary
  deadlines: ProjectionRecord[]
  open_loops_due: ProjectionRecord[]
  important_messages: ProjectionRecord[]
  project_updates: ProjectionRecord[]
  suggested_focus_blocks: ProjectionRecord[]
  family_items: ProjectionRecord[]
  health_admin_items: ProjectionRecord[]
  career_items: ProjectionRecord[]
  pending_approvals: ProjectionRecord[]
  sensitivity?: Sensitivity | null
  fixed_events: ProactiveFixedEvent[]
  core_tasks: ProactiveCoreTask[]
  deferred_risk: ProactiveDeferredRisk | null
  news_items: ProactiveNewsItem[]
  knowledge_item: ProactiveKnowledgeItem | null
  podcast?: ProactivePodcastEpisode | null
  first_action?: string
  state_checkin?: ProactiveStateCheckin | null
  delivery_status?: string
  delivered_at?: string | null
  opened_at?: string | null
  state_response?: Record<string, unknown> | null
}

export type ProactiveFixedEvent = {
  id?: string
  title?: string
  start_at?: string
  end_at?: string
  kind?: string
  source?: string
}

export type ProactiveCoreTask = {
  task_id?: string
  title?: string
  planned_minutes?: number
  life_domain?: string
  defer_count?: number
  defer_strategy?: string
}

export type ProactiveDeferredRisk = {
  task_id?: string
  title?: string
  defer_count?: number
  reason?: string
  risk?: string
  strategy?: string
}

export type ProactiveNewsItem = {
  title: string
  summary?: string
  source: string
  url: string
  published_at?: string
  topic?: string
  relevance_score?: number
  source_kind?: 'publisher' | 'social' | 'community'
  social_platform?: string
  social_author?: string
  follower_count?: number
  engagement_count?: number
  social_heat?: number
  canonical_source?: string
}

export type ProactivePodcastEpisode = {
  title: string
  script: string
  language: string
  duration_seconds: number
  generated_at: string
  provider: string
  playback_mode: string
  rules_version: string
  source_urls: string[]
  topics: string[]
}

export type ProactiveKnowledgeItem = {
  title: string
  summary?: string
  source: string
  url: string
  estimated_read_time?: number
}

export type ProactiveStateCheckin = {
  question?: string
  options?: Array<{ value: 'LOW' | 'NORMAL' | 'HIGH'; label: string }>
}

export type ProactiveMorningBrief = {
  id: string
  brief_date: string
  generated_at?: string
  summary?: string
  fixed_events: ProactiveFixedEvent[]
  core_tasks: ProactiveCoreTask[]
  deferred_risk: ProactiveDeferredRisk | null
  news_items: ProactiveNewsItem[]
  knowledge_item: ProactiveKnowledgeItem | null
  podcast: ProactivePodcastEpisode | null
  first_action?: string
  state_checkin?: ProactiveStateCheckin | null
  delivery_status?: string
  delivered_at?: string | null
  opened_at?: string | null
  state_response?: Record<string, unknown> | null
}

export type WakeConfiguration = {
  wake_enabled: boolean
  wake_time: string
  timezone: string
  weekdays: number[]
  brief_enabled: boolean
  news_enabled: boolean
  knowledge_enabled: boolean
  weather_enabled: boolean
  weather_city: 'Charlotte' | 'New York'
}

export type WakeWeather = {
  available: boolean
  provider?: string
  city: string
  observed_at?: string
  temperature_f?: number
  apparent_temperature_f?: number
  condition?: string
  high_f?: number
  low_f?: number
  precipitation_probability?: number
  spoken_summary: string
  source_url?: string
  error?: string
}

export type ProactiveInterestProfile = {
  interest_topics: string[]
  avoid_topics: string[]
  priority_topics: string[]
}

export type { ProactiveNewsTopic } from './newsTopics'

export type ProactiveNewsFeedback = {
  source_call_id: string
  liked_topics: ProactiveNewsTopic[]
  requested_topics: ProactiveNewsTopic[]
  less_topics: ProactiveNewsTopic[]
  overall_satisfaction: 'positive' | 'neutral' | 'negative' | 'unspecified'
  comment: string
  source: 'realtime' | 'ui'
}

export type ProactiveNewsFeedbackResult = {
  feedback: ProactiveNewsFeedback
  profile: ProactiveInterestProfile
  replayed: boolean
}

export type ProactiveCapabilities = {
  app_notification: boolean
  push_notification: boolean
  voice_playback: boolean
  system_alarm: boolean
}

export type XConnectionStatus = {
  configured: boolean
  connected: boolean
  health: string
  requires_authorization: boolean
  requires_credits: boolean
  username: string
  name: string
  redirect_uri: string
  error: string
}

export type SetupField = {
  key: string
  label: string
  group: 'local' | 'doubao' | 'openai' | 'social' | 'x' | 'scheduler'
  type: 'text' | 'password' | 'boolean' | 'number' | 'select'
  required: boolean
  optional: boolean
  help: string
  placeholder: string
  docs_url: string
  options: Array<{ value: string; label: string }>
  min_value: number | null
  max_value: number | null
  step: number | null
  secret: boolean
  value: string
  configured: boolean
  masked: boolean
}

export type SetupStatus = {
  groups: Array<{ id: string; title: string; summary: string }>
  fields: SetupField[]
  x_guide: {
    optional: boolean
    title: string
    benefits: string[]
    without_it: string
    steps: string[]
    where: string
  }
  ready: {
    doubao: boolean
    openai: boolean
    x: boolean
    brief: boolean
    playback: boolean
  }
  restart_required_keys: string[]
  saved?: boolean
}

export type ProactiveNotification = {
  id: string
  title: string
  body: string
  priority: string
  actions: Array<'ACCEPT' | 'DEFER' | 'REJECT' | 'ASK_WHY'>
  created_at: string
  delivery_status: string
  reaction?: string
  reacted_at?: string | null
}

export type TodayProjection = {
  request_id?: string
  brief: DailyBrief
}

export type MissionsProjection = {
  request_id?: string
  goals: ProjectionRecord[]
  projects: ProjectionRecord[]
}

export type MindProjection = {
  request_id?: string
  facts: ProjectionRecord[]
  preferences: ProjectionRecord[]
  patterns: ProjectionRecord[]
  memories: ProjectionRecord[]
  corrections: ProjectionRecord[]
  inferences: ProjectionRecord[]
}

export type Pagination = {
  limit: number
  offset: number
  returned: number
  has_more: boolean
  next_offset?: number | null
}

export type OpenLoopsProjection = {
  request_id?: string
  items: ProjectionRecord[]
  pagination?: Pagination
}

type ApiErrorShape = {
  error?: {
    code?: string
    message?: string
    details?: unknown
    request_id?: string
  }
  detail?: string
  request_id?: string
}

export class LifeApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: unknown

  constructor(
    message: string,
    options: { status: number; code?: string; requestId?: string; details?: unknown },
  ) {
    super(message)
    this.name = 'LifeApiError'
    this.status = options.status
    this.code = options.code ?? 'REQUEST_FAILED'
    this.requestId = options.requestId
    this.details = options.details
  }
}

async function requestProjection(path: string, signal?: AbortSignal): Promise<unknown> {
  const response = await fetch(`${API_V1_BASE}${path}`, {
    headers: authHeaders({ Accept: 'application/json' }),
    cache: 'no-store',
    signal,
  })

  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok) {
    const body = isRecord(payload) ? (payload as ApiErrorShape) : null
    const requestId = body?.error?.request_id ?? body?.request_id ?? response.headers.get('X-Request-ID') ?? undefined
    throw new LifeApiError(
      body?.error?.message ?? body?.detail ?? `请求失败 (${response.status})`,
      {
        status: response.status,
        code: body?.error?.code,
        requestId,
        details: body?.error?.details,
      },
    )
  }

  return payload
}

export async function fetchTodayProjection(
  signal?: AbortSignal,
): Promise<TodayProjection> {
  const payload = await requestProjection('/today', signal)
  const root = requireRecord(payload, '今日视图格式无效')
  const brief = requireRecord(root.brief, '今日简报格式无效')
  const today = recordOrEmpty(brief.today)
  const missions = recordOrEmpty(brief.missions)
  const serverDate = stringOrUndefined(brief.brief_date) ?? stringOrUndefined(brief.date) ?? ''

  return {
    request_id: stringOrUndefined(root.request_id),
    brief: {
      id: requiredId(brief, `brief:${serverDate || 'today'}`),
      owner_id: stringOrUndefined(brief.owner_id),
      date: stringOrUndefined(brief.date),
      brief_date: serverDate,
      generated_at: stringOrUndefined(brief.generated_at),
      as_of_event_id: nullableString(brief.as_of_event_id),
      summary: stringOrUndefined(brief.summary),
      today: {
        tasks: projectionArray(today.tasks),
      },
      missions: {
        goals: projectionArray(missions.goals),
        projects: projectionArray(missions.projects),
      },
      open_loops: projectionArray(brief.open_loops),
      risks: projectionArray(brief.risks),
      sources: sourceArray(brief.sources),
      top_priorities: projectionArray(brief.top_priorities),
      goal_next_actions: projectionArray(brief.goal_next_actions),
      waiting_external: projectionArray(brief.waiting_external),
      tomorrow_conflicts: projectionArray(brief.tomorrow_conflicts),
      recent_changes: projectionArray(brief.recent_changes),
      schedule_summary: scheduleSummaryOrUndefined(brief.schedule_summary),
      deadlines: projectionArray(brief.deadlines),
      open_loops_due: projectionArray(brief.open_loops_due),
      important_messages: projectionArray(brief.important_messages),
      project_updates: projectionArray(brief.project_updates),
      suggested_focus_blocks: projectionArray(brief.suggested_focus_blocks),
      family_items: projectionArray(brief.family_items),
      health_admin_items: projectionArray(brief.health_admin_items),
      career_items: projectionArray(brief.career_items),
      pending_approvals: projectionArray(brief.pending_approvals),
      sensitivity: nullableString(brief.sensitivity),
      fixed_events: fixedEventArray(brief.fixed_events),
      core_tasks: coreTaskArray(brief.core_tasks),
      deferred_risk: deferredRiskOrNull(brief.deferred_risk),
      news_items: newsItemArray(brief.news_items),
      knowledge_item: knowledgeItemOrNull(brief.knowledge_item),
      podcast: podcastEpisodeOrNull(brief.podcast),
      first_action: stringOrUndefined(brief.first_action),
      state_checkin: stateCheckinOrNull(brief.state_checkin),
      delivery_status: stringOrUndefined(brief.delivery_status),
      delivered_at: nullableString(brief.delivered_at),
      opened_at: nullableString(brief.opened_at),
      state_response: isRecord(brief.state_response) ? brief.state_response : null,
    },
  }
}

async function proactiveRequest(
  path: string,
  init: RequestInit = {},
): Promise<Record<string, unknown>> {
  const response = await fetch(`${API_V1_BASE}/proactive${path}`, {
    ...init,
    headers: authHeaders({
      Accept: 'application/json',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers || {}),
    }),
    cache: 'no-store',
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const body = isRecord(payload) ? payload as ApiErrorShape : null
    throw new LifeApiError(body?.detail || `请求失败 (${response.status})`, {
      status: response.status,
      code: body?.error?.code,
      details: body?.error?.details,
    })
  }
  return requireRecord(payload, '主动生活服务返回格式无效')
}

async function xRequest(path: string, init: RequestInit = {}): Promise<Record<string, unknown>> {
  const response = await fetch(`/api/x${path}`, {
    ...init,
    headers: authHeaders({
      Accept: 'application/json',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers || {}),
    }),
    cache: 'no-store',
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const body = isRecord(payload) ? payload as ApiErrorShape : null
    throw new LifeApiError(body?.detail || `X 请求失败 (${response.status})`, {
      status: response.status,
      code: body?.error?.code,
      details: body?.error?.details,
    })
  }
  return requireRecord(payload, 'X 连接服务返回格式无效')
}

export async function fetchXConnectionStatus(probe = false): Promise<XConnectionStatus> {
  const value = await xRequest(`/status?probe=${probe ? 'true' : 'false'}`)
  return {
    configured: value.configured === true,
    connected: value.connected === true,
    health: stringOrUndefined(value.health) || 'UNKNOWN',
    requires_authorization: value.requires_authorization === true,
    requires_credits: value.requires_credits === true,
    username: stringOrUndefined(value.username) || '',
    name: stringOrUndefined(value.name) || '',
    redirect_uri: stringOrUndefined(value.redirect_uri) || '',
    error: stringOrUndefined(value.error) || '',
  }
}

export async function startXOAuthConnection(): Promise<{ ok: boolean; authorization_url: string }> {
  const value = await xRequest('/oauth/start', { method: 'POST' })
  return {
    ok: value.ok === true,
    authorization_url: stringOrUndefined(value.authorization_url) || '',
  }
}

export async function disconnectXConnection(): Promise<void> {
  await xRequest('/disconnect', { method: 'POST' })
}

export async function fetchSetupStatus(): Promise<SetupStatus> {
  const response = await fetch(`${API_V1_BASE}/setup`, {
    headers: authHeaders({ Accept: 'application/json' }),
    cache: 'no-store',
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const body = isRecord(payload) ? payload as ApiErrorShape : null
    throw new LifeApiError(body?.detail || `配置读取失败 (${response.status})`, {
      status: response.status,
      code: body?.error?.code,
    })
  }
  return requireRecord(payload, '配置页格式无效') as SetupStatus
}

export async function saveSetupValues(values: Record<string, string>): Promise<SetupStatus> {
  const response = await fetch(`${API_V1_BASE}/setup`, {
    method: 'PUT',
    headers: authHeaders({
      Accept: 'application/json',
      'Content-Type': 'application/json',
    }),
    body: JSON.stringify({ values }),
    cache: 'no-store',
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const body = isRecord(payload) ? payload as ApiErrorShape : null
    throw new LifeApiError(body?.detail || `配置保存失败 (${response.status})`, {
      status: response.status,
      code: body?.error?.code,
    })
  }
  return requireRecord(payload, '配置页格式无效') as SetupStatus
}

export async function fetchProactiveCapabilities(): Promise<ProactiveCapabilities> {
  const value = await proactiveRequest('/capabilities')
  return {
    app_notification: value.app_notification === true,
    push_notification: value.push_notification === true,
    voice_playback: value.voice_playback === true,
    system_alarm: value.system_alarm === true,
  }
}

export async function fetchWakeConfiguration(): Promise<WakeConfiguration> {
  const root = await proactiveRequest('/wake-config')
  return wakeConfiguration(requireRecord(root.config, '起床配置格式无效'))
}

export async function fetchCurrentWakeWeather(): Promise<WakeWeather> {
  const value = await proactiveRequest('/weather/current')
  return {
    available: value.available === true,
    provider: stringOrUndefined(value.provider),
    city: stringOrUndefined(value.city) || 'Charlotte',
    observed_at: stringOrUndefined(value.observed_at),
    temperature_f: typeof value.temperature_f === 'number' ? value.temperature_f : undefined,
    apparent_temperature_f: typeof value.apparent_temperature_f === 'number' ? value.apparent_temperature_f : undefined,
    condition: stringOrUndefined(value.condition),
    high_f: typeof value.high_f === 'number' ? value.high_f : undefined,
    low_f: typeof value.low_f === 'number' ? value.low_f : undefined,
    precipitation_probability: typeof value.precipitation_probability === 'number'
      ? value.precipitation_probability
      : undefined,
    spoken_summary: stringOrUndefined(value.spoken_summary) || '天气暂时没有取到，我不猜测；现在先播今天的新闻晨报。',
    source_url: stringOrUndefined(value.source_url),
    error: stringOrUndefined(value.error),
  }
}

export async function recordAutomaticWakePlayback(input: {
  brief_id: string
  target_at: string
  weather_available: boolean
}): Promise<void> {
  await proactiveRequest('/wake-playback-receipt', {
    method: 'POST',
    body: JSON.stringify({ ...input, playback_mode: 'openai_realtime' }),
  })
}

export async function saveWakeConfiguration(config: WakeConfiguration): Promise<WakeConfiguration> {
  const root = await proactiveRequest('/wake-config', { method: 'PUT', body: JSON.stringify(config) })
  return wakeConfiguration(requireRecord(root.config, '起床配置格式无效'))
}

export async function fetchProactiveInterestProfile(): Promise<ProactiveInterestProfile> {
  const root = await proactiveRequest('/interest-profile')
  return interestProfile(requireRecord(root.profile, '兴趣设置格式无效'))
}

export async function saveProactiveInterestProfile(
  profile: ProactiveInterestProfile,
): Promise<ProactiveInterestProfile> {
  const root = await proactiveRequest('/interest-profile', {
    method: 'PUT',
    body: JSON.stringify(profile),
  })
  return interestProfile(requireRecord(root.profile, '兴趣设置格式无效'))
}

export async function generateProactiveMorningBrief(): Promise<ProactiveMorningBrief> {
  const root = await proactiveRequest('/morning-brief/generate', { method: 'POST', body: '{}' })
  const brief = proactiveMorningBrief(requireRecord(root.brief, '晨间简报格式无效'))
  await proactiveRequest(`/morning-brief/${encodeURIComponent(brief.id)}/open`, { method: 'POST' })
  return { ...brief, opened_at: new Date().toISOString() }
}

export async function refreshProactiveMorningNews(briefId: string): Promise<ProactiveMorningBrief> {
  const root = await proactiveRequest(`/morning-brief/${encodeURIComponent(briefId)}/news/refresh`, {
    method: 'POST',
  })
  return proactiveMorningBrief(requireRecord(root.brief, '晨间新闻格式无效'))
}

export async function generateProactivePodcast(briefId: string): Promise<ProactivePodcastEpisode> {
  const root = await proactiveRequest(`/morning-brief/${encodeURIComponent(briefId)}/podcast/generate`, {
    method: 'POST',
  })
  const episode = podcastEpisodeOrNull(root.podcast)
  if (!episode) throw new LifeApiError('中文播客格式无效', { status: 200, code: 'INVALID_RESPONSE' })
  return episode
}

export async function submitMorningNewsFeedback(
  briefId: string,
  feedback: ProactiveNewsFeedback,
): Promise<ProactiveNewsFeedbackResult> {
  const root = await proactiveRequest(`/morning-brief/${encodeURIComponent(briefId)}/news-feedback`, {
    method: 'POST',
    body: JSON.stringify(feedback),
  })
  return {
    feedback: newsFeedback(requireRecord(root.feedback, '新闻偏好反馈格式无效')),
    profile: interestProfile(requireRecord(root.profile, '兴趣设置格式无效')),
    replayed: root.replayed === true,
  }
}

export async function submitMorningState(
  briefId: string,
  value: 'LOW' | 'NORMAL' | 'HIGH',
): Promise<Record<string, unknown>> {
  return proactiveRequest(`/morning-brief/${encodeURIComponent(briefId)}/checkin`, {
    method: 'POST',
    body: JSON.stringify({ value }),
  })
}

export async function fetchProactiveNotifications(): Promise<ProactiveNotification[]> {
  const root = await proactiveRequest('/notifications?limit=30')
  if (!Array.isArray(root.items)) return []
  return root.items.filter(isRecord).map((item) => ({
    id: stringOrUndefined(item.id) || '',
    title: stringOrUndefined(item.title) || '沈昼提醒',
    body: stringOrUndefined(item.body) || '',
    priority: stringOrUndefined(item.priority) || 'P2',
    actions: Array.isArray(item.actions)
      ? item.actions.filter((value): value is ProactiveNotification['actions'][number] =>
        typeof value === 'string' && ['ACCEPT', 'DEFER', 'REJECT', 'ASK_WHY'].includes(value))
      : [],
    created_at: stringOrUndefined(item.created_at) || '',
    delivery_status: stringOrUndefined(item.delivery_status) || 'pending',
    reaction: stringOrUndefined(item.reaction),
    reacted_at: nullableString(item.reacted_at),
  })).filter((item) => item.id)
}

export async function reactToProactiveNotification(
  notificationId: string,
  reaction: ProactiveNotification['actions'][number],
): Promise<Record<string, unknown>> {
  return proactiveRequest(`/notifications/${encodeURIComponent(notificationId)}/reaction`, {
    method: 'POST',
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify({ reaction }),
  })
}

export async function fetchMissionsProjection(signal?: AbortSignal): Promise<MissionsProjection> {
  const payload = await requestProjection('/missions', signal)
  const root = requireRecord(payload, '目标视图格式无效')
  return {
    request_id: stringOrUndefined(root.request_id),
    goals: projectionArray(collectionItems(root.goals, '目标集合')),
    projects: projectionArray(collectionItems(root.projects, '项目集合')),
  }
}

export async function fetchMindProjection(signal?: AbortSignal): Promise<MindProjection> {
  const payload = await requestProjection('/mind', signal)
  const root = requireRecord(payload, '用户理解视图格式无效')
  return {
    request_id: stringOrUndefined(root.request_id),
    facts: projectionArray(collectionItems(root.facts, '用户事实集合')),
    preferences: projectionArray(collectionItems(root.preferences, '偏好集合')),
    patterns: projectionArray(collectionItems(root.patterns, '行为模式集合')),
    memories: projectionArray(collectionItems(root.memories, '记忆集合')),
    corrections: projectionArray(collectionItems(root.corrections, '用户纠正集合')),
    inferences: [],
  }
}

export async function fetchOpenLoopsProjection(
  signal?: AbortSignal,
): Promise<OpenLoopsProjection> {
  const payload = await requestProjection('/open-loops?limit=100&offset=0', signal)
  const root = requireRecord(payload, '开放循环视图格式无效')
  return {
    request_id: stringOrUndefined(root.request_id),
    items: projectionArray(root.items),
    pagination: paginationOrUndefined(root.pagination),
  }
}

export function projectionText(item: ProjectionRecord): string {
  if (item.title?.trim()) return item.title.trim()
  if (item.content?.trim()) return item.content.trim()
  if (item.summary?.trim()) return item.summary.trim()
  if (item.correction_text?.trim()) return item.correction_text.trim()
  if (item.key?.trim()) return item.key.trim()
  if (item.description?.trim()) return item.description.trim()
  if (typeof item.value === 'string' && item.value.trim()) return item.value.trim()
  return '未命名条目'
}

export function projectionValueText(item: ProjectionRecord): string | null {
  if (item.value === null || item.value === undefined) return null
  if (typeof item.value === 'string') return item.value.trim() || null
  if (typeof item.value === 'number' || typeof item.value === 'boolean') return String(item.value)
  try {
    return JSON.stringify(item.value)
  } catch {
    return null
  }
}

export function projectionSources(item: ProjectionRecord): SourceReference[] {
  if (item.sources?.length) return item.sources
  if (typeof item.source === 'string' && item.source.trim()) {
    return [{ source_type: item.source.trim(), label: item.source.trim() }]
  }
  if (item.source && typeof item.source === 'object') return [item.source]
  return []
}

function projectionArray(value: unknown): ProjectionRecord[] {
  if (!Array.isArray(value)) return []
  return value.filter(isRecord).map((item) => ({
    ...item,
    id: requiredId(item, 'projection'),
  })) as ProjectionRecord[]
}

function collectionItems(value: unknown, label: string): unknown {
  const collection = requireRecord(value, `${label}格式无效`)
  if (!Array.isArray(collection.items)) {
    throw new LifeApiError(`${label}缺少 items`, { status: 200, code: 'INVALID_RESPONSE' })
  }
  return collection.items
}

function sourceArray(value: unknown): SourceReference[] {
  if (!Array.isArray(value)) return []
  return value.filter(isRecord).map((item) => ({
    id: stringOrUndefined(item.id),
    source_type: stringOrUndefined(item.source_type),
    source_id: stringOrUndefined(item.source_id),
    observed_at: stringOrUndefined(item.observed_at),
    label: stringOrUndefined(item.label),
    confidence: numberOrUndefined(item.confidence),
    sensitivity: stringOrUndefined(item.sensitivity),
  }))
}

function scheduleSummaryOrUndefined(value: unknown): ScheduleSummary | undefined {
  if (!isRecord(value)) return undefined
  const source = value.source
  return {
    date: stringOrUndefined(value.date),
    active_task_count: numberOrUndefined(value.active_task_count),
    deadline_count: numberOrUndefined(value.deadline_count),
    open_loop_follow_up_count: numberOrUndefined(value.open_loop_follow_up_count),
    source: typeof source === 'string'
      ? source
      : isRecord(source)
        ? {
            id: stringOrUndefined(source.id),
            source_type: stringOrUndefined(source.source_type),
            source_id: stringOrUndefined(source.source_id),
            observed_at: stringOrUndefined(source.observed_at),
            label: stringOrUndefined(source.label),
            confidence: numberOrUndefined(source.confidence),
            sensitivity: stringOrUndefined(source.sensitivity),
          }
        : null,
  }
}

function fixedEventArray(value: unknown): ProactiveFixedEvent[] {
  if (!Array.isArray(value)) return []
  return value.filter(isRecord).map((item) => ({
    id: stringOrUndefined(item.id),
    title: stringOrUndefined(item.title),
    start_at: stringOrUndefined(item.start_at),
    end_at: stringOrUndefined(item.end_at),
    kind: stringOrUndefined(item.kind),
    source: stringOrUndefined(item.source),
  }))
}

function coreTaskArray(value: unknown): ProactiveCoreTask[] {
  if (!Array.isArray(value)) return []
  return value.filter(isRecord).map((item) => ({
    task_id: stringOrUndefined(item.task_id),
    title: stringOrUndefined(item.title),
    planned_minutes: numberOrUndefined(item.planned_minutes),
    life_domain: stringOrUndefined(item.life_domain),
    defer_count: numberOrUndefined(item.defer_count),
    defer_strategy: stringOrUndefined(item.defer_strategy),
  }))
}

function deferredRiskOrNull(value: unknown): ProactiveDeferredRisk | null {
  if (!isRecord(value) || Object.keys(value).length === 0) return null
  return {
    task_id: stringOrUndefined(value.task_id),
    title: stringOrUndefined(value.title),
    defer_count: numberOrUndefined(value.defer_count),
    reason: stringOrUndefined(value.reason),
    risk: stringOrUndefined(value.risk),
    strategy: stringOrUndefined(value.strategy),
  }
}

function newsItemArray(value: unknown): ProactiveNewsItem[] {
  if (!Array.isArray(value)) return []
  return value.filter(isRecord).map((item) => ({
    title: stringOrUndefined(item.title) || '',
    summary: stringOrUndefined(item.summary),
    source: stringOrUndefined(item.source) || '',
    url: stringOrUndefined(item.url) || '',
    published_at: stringOrUndefined(item.published_at),
    topic: stringOrUndefined(item.topic),
    relevance_score: numberOrUndefined(item.relevance_score),
    source_kind: ['publisher', 'social', 'community'].includes(String(item.source_kind))
      ? item.source_kind as ProactiveNewsItem['source_kind']
      : 'publisher',
    social_platform: stringOrUndefined(item.social_platform),
    social_author: stringOrUndefined(item.social_author),
    follower_count: numberOrUndefined(item.follower_count),
    engagement_count: numberOrUndefined(item.engagement_count),
    social_heat: numberOrUndefined(item.social_heat),
    canonical_source: stringOrUndefined(item.canonical_source),
  })).filter((item) => item.title && item.source && item.url)
}

function podcastEpisodeOrNull(value: unknown): ProactivePodcastEpisode | null {
  if (!isRecord(value) || Object.keys(value).length === 0) return null
  const title = stringOrUndefined(value.title)
  const script = stringOrUndefined(value.script)
  const generatedAt = stringOrUndefined(value.generated_at)
  if (!title || !script || !generatedAt) return null
  const strings = (input: unknown) => Array.isArray(input)
    ? input.filter((item): item is string => typeof item === 'string' && item.trim().length > 0)
    : []
  return {
    title,
    script,
    language: stringOrUndefined(value.language) || 'zh-CN',
    duration_seconds: numberOrUndefined(value.duration_seconds) || 60,
    generated_at: generatedAt,
    provider: stringOrUndefined(value.provider) || 'unknown',
    playback_mode: stringOrUndefined(value.playback_mode) || 'openai_realtime',
    rules_version: stringOrUndefined(value.rules_version) || '',
    source_urls: strings(value.source_urls),
    topics: strings(value.topics),
  }
}

function knowledgeItemOrNull(value: unknown): ProactiveKnowledgeItem | null {
  if (!isRecord(value) || Object.keys(value).length === 0) return null
  const title = stringOrUndefined(value.title)
  const source = stringOrUndefined(value.source)
  const url = stringOrUndefined(value.url)
  if (!title || !source || !url) return null
  return {
    title,
    summary: stringOrUndefined(value.summary),
    source,
    url,
    estimated_read_time: numberOrUndefined(value.estimated_read_time),
  }
}

function stateCheckinOrNull(value: unknown): ProactiveStateCheckin | null {
  if (!isRecord(value) || Object.keys(value).length === 0) return null
  const options = Array.isArray(value.options)
    ? value.options.filter(isRecord).flatMap((item) => {
      const choice = stringOrUndefined(item.value)
      const label = stringOrUndefined(item.label)
      return choice && label && ['LOW', 'NORMAL', 'HIGH'].includes(choice)
        ? [{ value: choice as 'LOW' | 'NORMAL' | 'HIGH', label }]
        : []
    })
    : []
  return { question: stringOrUndefined(value.question), options }
}

function proactiveMorningBrief(value: Record<string, unknown>): ProactiveMorningBrief {
  return {
    id: requiredId(value, 'morning-brief'),
    brief_date: stringOrUndefined(value.brief_date) || '',
    generated_at: stringOrUndefined(value.generated_at),
    summary: stringOrUndefined(value.summary),
    fixed_events: fixedEventArray(value.fixed_events),
    core_tasks: coreTaskArray(value.core_tasks),
    deferred_risk: deferredRiskOrNull(value.deferred_risk),
    news_items: newsItemArray(value.news_items),
    knowledge_item: knowledgeItemOrNull(value.knowledge_item),
    podcast: podcastEpisodeOrNull(value.podcast),
    first_action: stringOrUndefined(value.first_action),
    state_checkin: stateCheckinOrNull(value.state_checkin),
    delivery_status: stringOrUndefined(value.delivery_status),
    delivered_at: nullableString(value.delivered_at),
    opened_at: nullableString(value.opened_at),
    state_response: isRecord(value.state_response) ? value.state_response : null,
  }
}

function wakeConfiguration(value: Record<string, unknown>): WakeConfiguration {
  return {
    wake_enabled: value.wake_enabled === true,
    wake_time: stringOrUndefined(value.wake_time) || '06:50',
    timezone: stringOrUndefined(value.timezone) || 'America/New_York',
    weekdays: Array.isArray(value.weekdays)
      ? value.weekdays.filter((day): day is number => typeof day === 'number' && day >= 0 && day <= 6)
      : [0, 1, 2, 3, 4, 5, 6],
    brief_enabled: value.brief_enabled !== false,
    news_enabled: value.news_enabled !== false,
    knowledge_enabled: value.knowledge_enabled !== false,
    weather_enabled: value.weather_enabled !== false,
    weather_city: value.weather_city === 'New York' ? 'New York' : 'Charlotte',
  }
}

function interestProfile(value: Record<string, unknown>): ProactiveInterestProfile {
  const strings = (input: unknown) => Array.isArray(input)
    ? input.filter((item): item is string => typeof item === 'string' && item.trim().length > 0)
    : []
  return {
    interest_topics: strings(value.interest_topics),
    avoid_topics: strings(value.avoid_topics),
    priority_topics: strings(value.priority_topics),
  }
}

function newsFeedback(value: Record<string, unknown>): ProactiveNewsFeedback {
  const allowed = new Set<ProactiveNewsTopic>(NEWS_TOPIC_VALUES)
  const topics = (input: unknown): ProactiveNewsTopic[] => Array.isArray(input)
    ? input.filter((item): item is ProactiveNewsTopic =>
      typeof item === 'string' && allowed.has(item as ProactiveNewsTopic))
    : []
  const satisfaction = stringOrUndefined(value.overall_satisfaction)
  return {
    source_call_id: stringOrUndefined(value.source_call_id) || '',
    liked_topics: topics(value.liked_topics),
    requested_topics: topics(value.requested_topics),
    less_topics: topics(value.less_topics),
    overall_satisfaction: satisfaction && ['positive', 'neutral', 'negative', 'unspecified'].includes(satisfaction)
      ? satisfaction as ProactiveNewsFeedback['overall_satisfaction']
      : 'unspecified',
    comment: typeof value.comment === 'string' ? value.comment : '',
    source: value.source === 'ui' ? 'ui' : 'realtime',
  }
}

function paginationOrUndefined(value: unknown): Pagination | undefined {
  if (!isRecord(value)) return undefined
  return {
    limit: numberOr(value.limit, 0),
    offset: numberOr(value.offset, 0),
    returned: numberOr(value.returned, 0),
    has_more: value.has_more === true,
    next_offset: typeof value.next_offset === 'number' ? value.next_offset : null,
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function requireRecord(value: unknown, message: string): Record<string, unknown> {
  if (!isRecord(value)) throw new LifeApiError(message, { status: 200, code: 'INVALID_RESPONSE' })
  return value
}

function recordOrEmpty(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {}
}

function stringOrUndefined(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value.trim() : undefined
}

function nullableString(value: unknown): string | null | undefined {
  if (value === null) return null
  return stringOrUndefined(value)
}

function requiredId(value: Record<string, unknown>, fallback: string): string {
  const id = stringOrUndefined(value.id)
  if (!id) {
    throw new LifeApiError(`服务端返回了缺少稳定 ID 的 ${fallback}`, {
      status: 200,
      code: 'INVALID_RESPONSE',
    })
  }
  return id
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function numberOrUndefined(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

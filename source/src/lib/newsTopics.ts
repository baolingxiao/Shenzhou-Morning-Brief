/** Canonical news themes shown in settings and the daily post-podcast survey. */

export const NEWS_TOPIC_CHOICES = [
  { value: 'technology', label: '科技 / AI', group: 'daily' },
  { value: 'business', label: '财经 / 商业', group: 'daily' },
  { value: 'world', label: '国际 / 世界', group: 'daily' },
  { value: 'politics', label: '政治 / 政策', group: 'daily' },
  { value: 'health', label: '健康 / 民生', group: 'daily' },
  { value: 'travel', label: '旅游 / 出行', group: 'daily' },
  { value: 'food', label: '美食 / 餐饮', group: 'daily' },
  { value: 'science', label: '科学 / 太空', group: 'more' },
  { value: 'sports', label: '体育 / 赛事', group: 'more' },
  { value: 'culture', label: '文化 / 娱乐', group: 'more' },
  { value: 'education', label: '教育 / 职业', group: 'more' },
  { value: 'environment', label: '环境 / 气候', group: 'more' },
  { value: 'startups', label: '创业 / 创投', group: 'more' },
] as const

export type ProactiveNewsTopic = typeof NEWS_TOPIC_CHOICES[number]['value']

export const NEWS_TOPIC_VALUES = NEWS_TOPIC_CHOICES.map((choice) => choice.value)

export const DAILY_NEWS_SURVEY_QUESTION =
  '今天的新闻里，哪些内容你觉得不错？明天想多听哪一类？比如财经、旅游、美食、科技，直接告诉我就行。'

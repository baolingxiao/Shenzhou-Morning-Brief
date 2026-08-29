"""Canonical topic vocabulary shared by news retrieval and Realtime feedback."""

from __future__ import annotations


NEWS_TOPIC_VALUES = (
    "technology",
    "business",
    "world",
    "politics",
    "health",
    "travel",
    "food",
    "science",
    "sports",
    "culture",
    "education",
    "environment",
    "startups",
)

SUPPORTED_NEWS_TOPICS = frozenset(NEWS_TOPIC_VALUES)

DAILY_NEWS_SURVEY_QUESTION = (
    "今天的新闻里，哪些内容你觉得不错？明天想多听哪一类？"
    "比如财经、旅游、美食、科技，直接告诉我就行。"
)

NEWS_TOPIC_ALIASES = {
    "ai": "technology",
    "artificial-intelligence": "technology",
    "software-engineering": "technology",
    "github": "technology",
    "科技": "technology",
    "人工智能": "technology",
    "finance": "business",
    "财经": "business",
    "商业": "business",
    "政策": "politics",
    "政治": "politics",
    "国际": "world",
    "世界": "world",
    "民生": "health",
    "健康": "health",
    "旅行": "travel",
    "旅游": "travel",
    "美食": "food",
    "餐饮": "food",
    "店铺": "food",
    "科学": "science",
    "太空": "science",
    "体育": "sports",
    "赛事": "sports",
    "文化": "culture",
    "娱乐": "culture",
    "电影": "culture",
    "音乐": "culture",
    "教育": "education",
    "学习": "education",
    "职业": "education",
    "就业": "education",
    "环境": "environment",
    "气候": "environment",
    "创业": "startups",
    "创投": "startups",
    "初创": "startups",
}

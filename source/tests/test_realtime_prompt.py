# -*- coding: utf-8 -*-
"""Realtime prompt unit tests."""

from server.realtime_prompt import build_realtime_instructions, estimate_instruction_tokens


def test_build_realtime_instructions_uses_minimal_shared_core_and_voice_rules():
    text = build_realtime_instructions("34750dfcf3be", "test-session")
    assert "SHENZHOU_CORE_RULES_V2" in text
    assert "语音通道规则" in text
    assert "自然、简洁的口语" in text
    assert "不强制每次以问题结尾" in text
    assert "SHENZHOU_PERSONALITY_V1" in text
    assert "风趣、调皮可爱" in text
    assert "纯噪声、咳嗽、碰撞声" in text


def test_instructions_do_not_include_removed_persona_layers():
    text = build_realtime_instructions("34750dfcf3be", "test-session")
    for removed in (
        "Charm Composer",
        "NEURALPAL_REALTIME_CHARM_V1",
        "NEURALPAL_AGENT_DESKTOP_V1",
        "MBTI",
        "亲密度",
        "信任积分",
        "冷艳高傲女友",
        "其实啊",
        "让我想想",
    ):
        assert removed not in text


def test_character_and_user_profile_do_not_change_realtime_prompt():
    default = build_realtime_instructions(None, "a")
    custom = build_realtime_instructions(
        "another-character",
        "b",
        {"role": "user", "display_name": "自定义", "style_prompt": "撒娇"},
    )
    assert custom == default


def test_podcast_mode_adds_source_boundary_and_interruption_rules():
    default = build_realtime_instructions(None, "a")
    podcast = build_realtime_instructions(None, "a", mode="podcast_narration")
    assert "晨间新闻播客模式" not in default
    assert "晨间新闻播客模式" in podcast
    assert "唯一允许使用的事实边界" in podcast
    assert "用户在播报中开口时立即停止" in podcast
    assert "这份晨报来源还没有提供这个细节" in podcast
    assert "今天的新闻里，哪些内容你觉得不错" in podcast
    assert "科学/太空" in podcast
    assert "创业/创投/初创公司" in podcast
    assert "save_morning_news_feedback" in podcast
    assert "只有结果明确为 SUCCESS" in podcast


def test_instructions_under_openai_token_limit():
    text = build_realtime_instructions("34750dfcf3be", "test-session")
    tokens = estimate_instruction_tokens(text)
    assert tokens < 16_384, f"instructions too long: ~{tokens} tokens"

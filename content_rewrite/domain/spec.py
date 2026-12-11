"""Platform profiles, limits and gate labels for content_rewrite."""
from __future__ import annotations

ARTIFACT_KIND = "多平台成稿包"
MODEL_TASK = "按平台目标生成不同内容结构并验证字数事实"

SCHEMA_VERSION = "0.2"
POLICY_VERSION = "CRW-POL-2026.1"
REPORT_PREFIX = "CRW-"

PLATFORMS = ("wechat", "xiaohongshu", "weibo", "linkedin", "shortvideo")

PLATFORM_LABELS = {
    "wechat": "公众号长文",
    "xiaohongshu": "小红书笔记",
    "weibo": "微博短评",
    "linkedin": "领英动态",
    "shortvideo": "短视频口播",
}

PLATFORM_STRUCTURES = {
    "wechat": ("引子", "背景", "要点", "行动"),
    "xiaohongshu": ("钩子", "体验", "清单", "互动"),
    "weibo": ("观点", "展开", "收束"),
    "linkedin": ("结论", "论据", "启发"),
    "shortvideo": ("钩子", "冲突", "解法", "号召"),
}

# (min, max) in counted characters: CJK chars + latin/number tokens.
TITLE_RANGE = {
    "wechat": (8, 24),
    "xiaohongshu": (6, 20),
    "weibo": (4, 16),
    "linkedin": (10, 40),
    "shortvideo": (6, 18),
}
BODY_RANGE = {
    "wechat": (240, 520),
    "xiaohongshu": (160, 340),
    "weibo": (70, 170),
    "linkedin": (200, 420),
    "shortvideo": (120, 260),
}
HASHTAG_RANGE = {
    "wechat": (0, 0),
    "xiaohongshu": (3, 6),
    "weibo": (1, 3),
    "linkedin": (2, 4),
    "shortvideo": (1, 4),
}
ALLOWS_LINKS = {"wechat": True, "xiaohongshu": False, "weibo": False, "linkedin": True,
                "shortvideo": False}

TONE_NOTES = {
    "wechat": "完整叙事，先讲清为什么再讲怎么做，克制不夸张",
    "xiaohongshu": "第一人称体验，短句，可操作清单，口语",
    "weibo": "一句话观点 + 两条支撑，短，不写长段落",
    "linkedin": "结论先行，论据克制，给同行一条可迁移的做法",
    "shortvideo": "口播节奏，前三秒钩子，冲突清楚，号召明确",
}

SECTION_MIN_CHARS = 20
PLATFORMS_MIN = 1
PLATFORMS_MAX = 5
SIMILARITY_MAX = 0.75
CHANGES_MIN = 3
CHANGES_MAX = 8
REASON_MIN = 8
REASON_MAX = 80
SUMMARY_MIN = 120
SUMMARY_MAX = 400
CHECK_TEXT_MIN = 12
CHECK_TEXT_MAX = 80
RISK_TEXT_MIN = 14
RISK_TEXT_MAX = 100
CHECKS_MIN = 2
CHECKS_MAX = 4
RISKS_MIN = 2
RISKS_MAX = 3
SOURCE_IDS_MAX = 3

BANNED_TERMS = ("第一", "顶级", "极致", "绝对", "永久", "100%", "最好", "最强", "最佳", "最高")
FORBIDDEN_PHRASES = ("保证爆款", "包上热门", "稳赚不赔", "零风险", "刷量", "必上榜")

ACTION_WORDS = ("评论", "收藏", "转发", "私信", "预约", "留言", "关注", "试试", "报名")

RULES = (
    ("R-FACTS-01", "原稿字数、段落、数字与链接由程序测算，模型必须原样回显"),
    ("R-WINDOW-01", "每个平台的标题与正文必须落在该平台画像的字数窗口内"),
    ("R-KEEP-01", "原稿数字、允许链接的平台上的链接、must_keep 短语必须保留"),
    ("R-DIFF-01", "跨平台正文二元组相似度不得高于 0.75，标题不得重复"),
    ("R-CHANGE-01", "改动清单必须逐条对应原稿片段，且覆盖全部目标平台"),
)

CHECK_LABELS = {
    "G1-1": "回显原稿标题字数",
    "G1-2": "回显原稿正文字数",
    "G1-3": "回显原稿段落数",
    "G1-4": "回显原稿数字 token 集合",
    "G1-5": "回显原稿链接集合",
    "G1-6": "回显请求的平台清单",
    "G1-7": "各平台字数声明等于实测",
    "G2-1": "平台无缺失无多余",
    "G2-2": "结构标签与平台画像一致且有序",
    "G2-3": "分节非空且标签不重复",
    "G2-4": "标题字数在平台窗口内",
    "G2-5": "正文字数在平台窗口内",
    "G2-6": "每个分节不少于 20 字",
    "G3-1": "每个平台保留全部原稿数字",
    "G3-2": "链接按平台规则保留或禁入",
    "G3-3": "每个平台包含 must_keep 短语",
    "G3-4": "成稿正文无禁用词与承诺话术",
    "G3-5": "成稿数字不超出原稿数字",
    "G4-1": "话题标签数量在平台窗口内",
    "G4-2": "话题标签格式合法且不重复",
    "G4-3": "跨平台正文相似度不超过上限",
    "G4-4": "结尾分节含行动指令词",
    "G4-5": "各平台标题互不相同",
    "G5-1": "改动条数在 3 到 8 之间",
    "G5-2": "改动平台合法且原稿片段可在原稿中找到",
    "G5-3": "改动理由 8 到 80 字",
    "G5-4": "改动覆盖全部目标平台",
    "G6-1": "策略说明 120 到 400 字且含五个锚点",
    "G6-2": "自检 2 到 4 条、风险 2 到 3 条且长度合法",
    "G6-3": "标题与说明无禁用词",
    "G6-4": "来源引用合法",
    "G7-1": "报告八节齐全",
    "G7-2": "平台表行数等于平台数",
}

REPORT_SECTIONS = (
    "## 1. 改写结论",
    "## 2. 原稿与硬事实",
    "## 3. 平台结构对照",
    "## 4. 各平台成稿",
    "## 5. 字数事实验证",
    "## 6. 差异化检查",
    "## 7. 改动清单",
    "## 8. 校验与风险",
)


def platform_profile(platform: str) -> dict[str, object]:
    return {
        "platform": platform,
        "label": PLATFORM_LABELS[platform],
        "structure": list(PLATFORM_STRUCTURES[platform]),
        "title_range": list(TITLE_RANGE[platform]),
        "body_range": list(BODY_RANGE[platform]),
        "hashtag_range": list(HASHTAG_RANGE[platform]),
        "allows_links": ALLOWS_LINKS[platform],
        "tone": TONE_NOTES[platform],
    }


__all__ = [
    "ACTION_WORDS",
    "ALLOWS_LINKS",
    "ARTIFACT_KIND",
    "BANNED_TERMS",
    "BODY_RANGE",
    "CHANGES_MAX",
    "CHANGES_MIN",
    "CHECK_LABELS",
    "CHECK_TEXT_MAX",
    "CHECK_TEXT_MIN",
    "FORBIDDEN_PHRASES",
    "HASHTAG_RANGE",
    "MODEL_TASK",
    "PLATFORMS",
    "PLATFORMS_MAX",
    "PLATFORMS_MIN",
    "PLATFORM_LABELS",
    "PLATFORM_STRUCTURES",
    "POLICY_VERSION",
    "REASON_MAX",
    "REASON_MIN",
    "REPORT_PREFIX",
    "REPORT_SECTIONS",
    "RISKS_MAX",
    "RISKS_MIN",
    "RISK_TEXT_MAX",
    "RISK_TEXT_MIN",
    "RULES",
    "SCHEMA_VERSION",
    "SECTION_MIN_CHARS",
    "SIMILARITY_MAX",
    "SOURCE_IDS_MAX",
    "SUMMARY_MAX",
    "SUMMARY_MIN",
    "TITLE_RANGE",
    "TONE_NOTES",
    "platform_profile",
]

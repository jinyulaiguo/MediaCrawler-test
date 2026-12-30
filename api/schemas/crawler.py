# -*- coding: utf-8 -*-
# Copyright (c) 2025 relakkes@gmail.com
#
# This file is part of MediaCrawler project.
# Repository: https://github.com/NanmiCoder/MediaCrawler/blob/main/api/schemas/crawler.py
# GitHub: https://github.com/NanmiCoder
# Licensed under NON-COMMERCIAL LEARNING LICENSE 1.1
#
# 声明：本代码仅供学习和研究目的使用。使用者应遵守以下原则：
# 1. 不得用于任何商业用途。
# 2. 使用时应遵守目标平台的使用条款和robots.txt规则。
# 3. 不得进行大规模爬取或对平台造成运营干扰。
# 4. 应合理控制请求频率，避免给目标平台带来不必要的负担。
# 5. 不得用于任何非法或不当的用途。
#
# 详细许可条款请参阅项目根目录下的LICENSE文件。
# 使用本代码即表示您同意遵守上述原则和LICENSE中的所有条款。

from enum import Enum
from typing import Optional, Literal, List
from pydantic import BaseModel, Field


MAX_API_LIMIT_COUNT = 10000


class PlatformEnum(str, Enum):
    """Supported media platforms"""
    XHS = "xhs"
    DOUYIN = "dy"
    KUAISHOU = "ks"
    BILIBILI = "bili"
    WEIBO = "wb"
    TIEBA = "tieba"
    ZHIHU = "zhihu"
    XIANYU = "xy"
    BOSS = "boss"
    X = "x"
    REDDIT = "reddit"
    APPSTORE = "appstore"
    CWS = "cws"
    G2 = "g2"


class LoginTypeEnum(str, Enum):
    """Login method"""
    QRCODE = "qrcode"
    PHONE = "phone"
    COOKIE = "cookie"


class CrawlerTypeEnum(str, Enum):
    """Crawler type"""
    SEARCH = "search"
    DETAIL = "detail"
    CREATOR = "creator"


class SaveDataOptionEnum(str, Enum):
    """Data save option"""
    CSV = "csv"
    DB = "db"
    JSON = "json"
    JSONL = "jsonl"
    SQLITE = "sqlite"
    MONGODB = "mongodb"
    EXCEL = "excel"


class EngineEnum(str, Enum):
    """Crawler execution engine"""
    NATIVE = "native"
    EGO_LITE = "ego_lite"


class CrawlerStartRequest(BaseModel):
    """Crawler start request"""
    platform: Optional[PlatformEnum] = None
    platforms: Optional[List[PlatformEnum]] = None
    engine: EngineEnum = EngineEnum.NATIVE
    login_type: LoginTypeEnum = LoginTypeEnum.QRCODE
    crawler_type: CrawlerTypeEnum = CrawlerTypeEnum.SEARCH
    keywords: str = ""  # Keywords for search mode
    specified_ids: str = ""  # Post/video ID list for detail mode, comma-separated
    creator_ids: str = ""  # Creator ID list for creator mode, comma-separated
    start_page: int = 1
    enable_comments: bool = True
    enable_sub_comments: bool = False
    enable_media: bool = False
    save_option: SaveDataOptionEnum = SaveDataOptionEnum.JSONL
    cookies: str = ""
    headless: bool = False
    max_notes_count: Optional[int] = Field(default=None, ge=1, le=MAX_API_LIMIT_COUNT)
    max_comments_count: Optional[int] = Field(default=None, ge=1, le=MAX_API_LIMIT_COUNT)
    min_delay_sec: Optional[float] = Field(default=None, ge=0.0, le=60.0)
    max_delay_sec: Optional[float] = Field(default=None, ge=0.0, le=120.0)
    xhs_sort_type: str = "general"
    xhs_note_type: str = "all"
    xhs_publish_time: str = "all"
    xhs_search_scope: str = "all"
    xhs_location: str = "all"
    dy_sort_type: str = "0"
    dy_publish_time: str = "0"
    dy_duration: str = "all"
    dy_search_scope: str = "all"
    dy_content_type: str = "all"
    xy_sort_type: str = "default"
    xy_price_min: str = ""
    xy_price_max: str = ""
    xy_quick_tags: str = ""
    boss_city: str = "100010000"
    boss_job_type: str = "0"
    boss_salary: str = "0"
    boss_experience: str = "0"
    boss_degree: str = "0"
    boss_scale: str = "0"
    boss_stage: str = "0"
    x_sort_tab: str = "top"
    x_lang: str = "all"
    x_min_faves: int = 0
    x_min_retweets: int = 0
    x_since: str = ""
    x_until: str = ""
    reddit_sort: str = "relevance"
    reddit_time_range: str = "all"
    reddit_subreddit: str = ""
    appstore_country: str = "us"
    appstore_rating: str = "1_3"
    appstore_sort: str = "mostrecent"
    appstore_min_len: int = 10
    cws_lang: str = "en"
    cws_rating: str = "1_3"
    cws_sort: str = "recent"
    cws_min_len: int = 10
    g2_rating: str = "1_3"
    g2_sort: str = "most_recent"
    g2_min_len: int = 10

    def resolved_platforms(self) -> List[PlatformEnum]:
        """Return deduplicated ordered platform list."""
        raw = self.platforms if self.platforms else ([self.platform] if self.platform else [PlatformEnum.XHS])
        seen = set()
        result: List[PlatformEnum] = []
        for item in raw:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result


class CrawlerStatusResponse(BaseModel):
    """Crawler status response"""
    status: Literal["idle", "running", "stopping", "error"]
    platform: Optional[str] = None
    crawler_type: Optional[str] = None
    started_at: Optional[str] = None
    error_message: Optional[str] = None
    running_count: int = 0
    queued_count: int = 0
    running_platforms: List[str] = Field(default_factory=list)


class LogEntry(BaseModel):
    """Log entry"""
    id: int
    timestamp: str
    level: Literal["info", "warning", "error", "success", "debug"]
    message: str
    task_id: Optional[str] = None
    platform: Optional[str] = None


class DataFileInfo(BaseModel):
    """Data file information"""
    name: str
    path: str
    size: int
    modified_at: str
    record_count: Optional[int] = None

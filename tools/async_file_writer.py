# -*- coding: utf-8 -*-
# Copyright (c) 2025 relakkes@gmail.com
#
# This file is part of MediaCrawler project.
# Repository: https://github.com/NanmiCoder/MediaCrawler/blob/main/tools/async_file_writer.py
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

import asyncio
import csv
import json
import os
import pathlib
import re
from datetime import datetime
from typing import Dict, List, Optional, Set
import aiofiles
import config
from tools.utils import utils
from tools.words import AsyncWordCloudGenerator
from var import source_keyword_var

_PRIMARY_ID_KEYS = (
    "review_id",
    "comment_id",
    "note_id",
    "aweme_id",
    "item_id",
    "job_id",
    "tweet_id",
    "video_id",
    "bvid",
    "aid",
    "post_id",
    "content_id",
    "user_id",
    "creator_id",
    "id",
)


class AsyncFileWriter:
    def __init__(self, platform: str, crawler_type: str):
        self.lock = asyncio.Lock()
        self.platform = platform
        self.crawler_type = crawler_type
        self.wordcloud_generator = AsyncWordCloudGenerator() if config.ENABLE_GET_WORDCLOUD else None
        self._known_ids: Dict[str, Set[str]] = {}

    @staticmethod
    def _extract_item_id(item: Dict) -> Optional[str]:
        if not isinstance(item, dict):
            return None
        for key in _PRIMARY_ID_KEYS:
            val = item.get(key)
            if val is not None and str(val).strip() != "":
                return f"{key}:{str(val).strip()}"
        return None

    @staticmethod
    def _read_jsonl_ids(file_path: str) -> Set[str]:
        ids: Set[str] = set()
        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            return ids
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                item_id = AsyncFileWriter._extract_item_id(obj)
                if item_id:
                    ids.add(item_id)
        return ids

    @staticmethod
    def _read_json_ids(file_path: str) -> Set[str]:
        ids: Set[str] = set()
        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            return ids
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data = [data]
            if isinstance(data, list):
                for obj in data:
                    item_id = AsyncFileWriter._extract_item_id(obj)
                    if item_id:
                        ids.add(item_id)
        except Exception:
            pass
        return ids

    @staticmethod
    def _read_csv_ids(file_path: str) -> Set[str]:
        ids: Set[str] = set()
        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            return ids
        try:
            with open(file_path, "r", newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    item_id = AsyncFileWriter._extract_item_id(row)
                    if item_id:
                        ids.add(item_id)
        except Exception:
            pass
        return ids

    def get_existing_raw_ids(self, file_type: str, item_type: str) -> Set[str]:
        """Return bare IDs (without key prefix) already persisted in today's target file."""
        file_path = self._get_file_path(file_type, item_type)
        if file_type == "jsonl":
            tagged = self._read_jsonl_ids(file_path)
        elif file_type == "json":
            tagged = self._read_json_ids(file_path)
        elif file_type == "csv":
            tagged = self._read_csv_ids(file_path)
        else:
            tagged = set()
        return {entry.split(":", 1)[1] for entry in tagged if ":" in entry}

    def get_all_existing_raw_ids(self, item_type: str = "contents") -> Set[str]:
        """Return bare IDs across all historical dates, keywords, and file formats for this platform."""
        platform_root = pathlib.Path(
            f"{config.SAVE_DATA_PATH}/{self.platform}" if config.SAVE_DATA_PATH else f"data/{self.platform}"
        )
        if not platform_root.exists():
            return set()

        readers = {
            "jsonl": self._read_jsonl_ids,
            "json": self._read_json_ids,
            "csv": self._read_csv_ids,
        }
        tagged: Set[str] = set()
        for ext, reader in readers.items():
            subdir = platform_root / ext
            if not subdir.is_dir():
                continue
            for file_path in subdir.glob(f"*_{item_type}_*.{ext}"):
                tagged.update(reader(str(file_path)))
        return {entry.split(":", 1)[1] for entry in tagged if ":" in entry}

    @staticmethod
    def _stamp_crawl_time(item: Dict) -> Dict:
        """Attach readable crawl_date and crawl_time if not already present."""
        stamped = dict(item)
        now = datetime.now()
        stamped.setdefault("crawl_date", now.strftime("%Y-%m-%d"))
        stamped.setdefault("crawl_time", now.strftime("%Y-%m-%d %H:%M:%S"))
        return stamped

    @staticmethod
    def _sanitize_topic(keyword: str) -> str:
        """将搜索主题清洗为安全的文件名片段。"""
        cleaned = re.sub(r'[\\/:*?"<>|\s]+', '_', (keyword or '').strip()).strip('_')
        return cleaned[:40]

    def _get_file_path(self, file_type: str, item_type: str) -> str:
        if config.SAVE_DATA_PATH:
            base_path = f"{config.SAVE_DATA_PATH}/{self.platform}/{file_type}"
        else:
            base_path = f"data/{self.platform}/{file_type}"
        pathlib.Path(base_path).mkdir(parents=True, exist_ok=True)
        topic = self._sanitize_topic(source_keyword_var.get())
        if topic:
            parts = [p for p in (self.crawler_type, topic, item_type, utils.get_current_date()) if p]
            file_name = f"{'_'.join(parts)}.{file_type}"
        else:
            file_name = f"{self.crawler_type}_{item_type}_{utils.get_current_date()}.{file_type}"
        return f"{base_path}/{file_name}"

    async def write_to_csv(self, item: Dict, item_type: str):
        item = self._stamp_crawl_time(item)
        file_path = self._get_file_path('csv', item_type)
        item_id = self._extract_item_id(item)
        async with self.lock:
            known = self._known_ids.get(file_path)
            if known is None:
                known = self._read_csv_ids(file_path)
                self._known_ids[file_path] = known

            if item_id and item_id in known and os.path.exists(file_path):
                rows: List[Dict] = []
                fieldnames = list(item.keys())
                with open(file_path, 'r', newline='', encoding='utf-8-sig') as rf:
                    reader = csv.DictReader(rf)
                    if reader.fieldnames:
                        fieldnames = list(reader.fieldnames)
                        for k in item.keys():
                            if k not in fieldnames:
                                fieldnames.append(k)
                    replaced = False
                    for row in reader:
                        if self._extract_item_id(row) == item_id:
                            rows.append(item)
                            replaced = True
                        else:
                            rows.append(row)
                    if not replaced:
                        rows.append(item)
                with open(file_path, 'w', newline='', encoding='utf-8-sig') as wf:
                    writer = csv.DictWriter(wf, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(rows)
                return

            file_exists = os.path.exists(file_path)
            async with aiofiles.open(file_path, 'a', newline='', encoding='utf-8-sig') as f:
                writer = csv.DictWriter(f, fieldnames=item.keys())
                if not file_exists or await f.tell() == 0:
                    await writer.writeheader()
                await writer.writerow(item)
            if item_id:
                known.add(item_id)

    async def write_to_jsonl(self, item: Dict, item_type: str):
        item = self._stamp_crawl_time(item)
        file_path = self._get_file_path('jsonl', item_type)
        item_id = self._extract_item_id(item)
        async with self.lock:
            known = self._known_ids.get(file_path)
            if known is None:
                known = self._read_jsonl_ids(file_path)
                self._known_ids[file_path] = known

            if item_id and item_id in known and os.path.exists(file_path):
                new_lines: List[str] = []
                replaced = False
                async with aiofiles.open(file_path, 'r', encoding='utf-8') as rf:
                    async for raw in rf:
                        stripped = raw.strip()
                        if not stripped:
                            continue
                        try:
                            obj = json.loads(stripped)
                        except json.JSONDecodeError:
                            new_lines.append(stripped)
                            continue
                        if self._extract_item_id(obj) == item_id:
                            new_lines.append(json.dumps(item, ensure_ascii=False))
                            replaced = True
                        else:
                            new_lines.append(stripped)
                if not replaced:
                    new_lines.append(json.dumps(item, ensure_ascii=False))
                async with aiofiles.open(file_path, 'w', encoding='utf-8') as wf:
                    await wf.write('\n'.join(new_lines) + '\n')
                return

            async with aiofiles.open(file_path, 'a', encoding='utf-8') as f:
                await f.write(json.dumps(item, ensure_ascii=False) + '\n')
            if item_id:
                known.add(item_id)

    async def write_single_item_to_json(self, item: Dict, item_type: str):
        item = self._stamp_crawl_time(item)
        file_path = self._get_file_path('json', item_type)
        item_id = self._extract_item_id(item)
        async with self.lock:
            existing_data = []
            if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                async with aiofiles.open(file_path, 'r', encoding='utf-8') as f:
                    try:
                        content = await f.read()
                        if content:
                            existing_data = json.loads(content)
                        if not isinstance(existing_data, list):
                            existing_data = [existing_data]
                    except json.JSONDecodeError:
                        existing_data = []

            replaced = False
            if item_id:
                for idx, old in enumerate(existing_data):
                    if self._extract_item_id(old) == item_id:
                        existing_data[idx] = item
                        replaced = True
                        break
            if not replaced:
                existing_data.append(item)

            async with aiofiles.open(file_path, 'w', encoding='utf-8') as f:
                await f.write(json.dumps(existing_data, ensure_ascii=False, indent=4))
            known = self._known_ids.setdefault(file_path, set())
            if item_id:
                known.add(item_id)

    async def generate_wordcloud_from_comments(self):
        """
        Generate wordcloud from comments data
        Only works when ENABLE_GET_WORDCLOUD and ENABLE_GET_COMMENTS are True
        """
        if not config.ENABLE_GET_WORDCLOUD or not config.ENABLE_GET_COMMENTS:
            return

        if not self.wordcloud_generator:
            return

        try:
            # Read comments from JSON or JSONL file
            comments_data = []
            jsonl_file_path = self._get_file_path('jsonl', 'comments')
            json_file_path = self._get_file_path('json', 'comments')

            if os.path.exists(jsonl_file_path) and os.path.getsize(jsonl_file_path) > 0:
                async with aiofiles.open(jsonl_file_path, 'r', encoding='utf-8') as f:
                    async for line in f:
                        line = line.strip()
                        if line:
                            try:
                                comments_data.append(json.loads(line))
                            except json.JSONDecodeError:
                                continue
            elif os.path.exists(json_file_path) and os.path.getsize(json_file_path) > 0:
                async with aiofiles.open(json_file_path, 'r', encoding='utf-8') as f:
                    content = await f.read()
                    if content:
                        comments_data = json.loads(content)
                        if not isinstance(comments_data, list):
                            comments_data = [comments_data]

            if not comments_data:
                utils.logger.info(f"[AsyncFileWriter.generate_wordcloud_from_comments] No comments data found")
                return

            # Filter comments data to only include 'content' field
            # Handle different comment data structures across platforms
            filtered_data = []
            for comment in comments_data:
                if isinstance(comment, dict):
                    # Try different possible content field names
                    content_text = comment.get('content') or comment.get('comment_text') or comment.get('text') or ''
                    if content_text:
                        filtered_data.append({'content': content_text})

            if not filtered_data:
                utils.logger.info(f"[AsyncFileWriter.generate_wordcloud_from_comments] No valid comment content found")
                return

            # Generate wordcloud
            if config.SAVE_DATA_PATH:
                words_base_path = f"{config.SAVE_DATA_PATH}/{self.platform}/words"
            else:
                words_base_path = f"data/{self.platform}/words"
            pathlib.Path(words_base_path).mkdir(parents=True, exist_ok=True)
            words_file_prefix = f"{words_base_path}/{self.crawler_type}_comments_{utils.get_current_date()}"

            utils.logger.info(f"[AsyncFileWriter.generate_wordcloud_from_comments] Generating wordcloud from {len(filtered_data)} comments")
            await self.wordcloud_generator.generate_word_frequency_and_cloud(filtered_data, words_file_prefix)
            utils.logger.info(f"[AsyncFileWriter.generate_wordcloud_from_comments] Wordcloud generated successfully at {words_file_prefix}")

        except Exception as e:
            utils.logger.error(f"[AsyncFileWriter.generate_wordcloud_from_comments] Error generating wordcloud: {e}")

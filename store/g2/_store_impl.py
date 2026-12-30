# -*- coding: utf-8 -*-
"""G2 storage implementations."""

from typing import Dict

from base.base_crawler import AbstractStore
from tools.async_file_writer import AsyncFileWriter
from var import crawler_type_var


class G2CsvStoreImplement(AbstractStore):
    def __init__(self):
        self.file_writer = AsyncFileWriter(
            crawler_type=crawler_type_var.get(),
            platform="g2",
        )

    async def store_content(self, content_item: Dict):
        await self.file_writer.write_to_csv(item=content_item, item_type="contents")

    async def store_comment(self, comment_item: Dict):
        await self.file_writer.write_to_csv(item=comment_item, item_type="comments")

    async def store_creator(self, creator: Dict):
        await self.file_writer.write_to_csv(item=creator, item_type="creators")


class G2JsonStoreImplement(AbstractStore):
    def __init__(self):
        self.file_writer = AsyncFileWriter(
            crawler_type=crawler_type_var.get(),
            platform="g2",
        )

    async def store_content(self, content_item: Dict):
        await self.file_writer.write_single_item_to_json(item=content_item, item_type="contents")

    async def store_comment(self, comment_item: Dict):
        await self.file_writer.write_single_item_to_json(item=comment_item, item_type="comments")

    async def store_creator(self, creator: Dict):
        await self.file_writer.write_single_item_to_json(item=creator, item_type="creators")


class G2JsonlStoreImplement(AbstractStore):
    def __init__(self):
        self.file_writer = AsyncFileWriter(
            crawler_type=crawler_type_var.get(),
            platform="g2",
        )

    async def store_content(self, content_item: Dict):
        await self.file_writer.write_to_jsonl(item=content_item, item_type="contents")

    async def store_comment(self, comment_item: Dict):
        await self.file_writer.write_to_jsonl(item=comment_item, item_type="comments")

    async def store_creator(self, creator: Dict):
        await self.file_writer.write_to_jsonl(item=creator, item_type="creators")


class G2ExcelStoreImplement:
    """G2 Excel storage implementation - Global singleton."""

    def __new__(cls, *args, **kwargs):
        from store.excel_store_base import ExcelStoreBase
        return ExcelStoreBase.get_instance(
            platform="g2",
            crawler_type=crawler_type_var.get(),
        )

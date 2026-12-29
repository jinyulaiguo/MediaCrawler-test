# -*- coding: utf-8 -*-
"""Xianyu (Goofish) store factory and item normalization helpers."""

from typing import Any, Dict, List

import config
from base.base_crawler import AbstractStore
from tools import utils
from tools.user_hash import anonymize_user_id, mask_nickname
from var import source_keyword_var

from ._store_impl import (
    XianyuCsvStoreImplement,
    XianyuExcelStoreImplement,
    XianyuJsonStoreImplement,
    XianyuJsonlStoreImplement,
)


class XianyuStoreFactory:
    STORES = {
        "csv": XianyuCsvStoreImplement,
        "json": XianyuJsonStoreImplement,
        "jsonl": XianyuJsonlStoreImplement,
        "excel": XianyuExcelStoreImplement,
    }

    @staticmethod
    def create_store() -> AbstractStore:
        store_class = XianyuStoreFactory.STORES.get(config.SAVE_DATA_OPTION)
        if not store_class:
            raise ValueError(
                "[XianyuStoreFactory.create_store] Invalid save option; xianyu supports csv, json, jsonl, excel"
            )
        return store_class()


def _extract_image_urls(item_do: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for img in item_do.get("imageInfos") or []:
        if isinstance(img, dict):
            u = img.get("url") or img.get("picUrl") or ""
            if u:
                urls.append(u)
    return urls


def _extract_cpv_tags(item_do: Dict[str, Any]) -> List[str]:
    tags: List[str] = []
    for cpv in item_do.get("cpvLabels") or []:
        if isinstance(cpv, dict):
            pname = str(cpv.get("propertyName") or "").strip()
            vname = str(cpv.get("valueName") or "").strip()
            if pname and vname:
                tags.append(f"{pname}:{vname}")
            elif vname:
                tags.append(vname)
    return tags


def _extract_credit_label(seller_do: Dict[str, Any]) -> str:
    zhima = seller_do.get("zhimaLevelInfo") or {}
    if isinstance(zhima, dict) and zhima.get("levelName"):
        return str(zhima.get("levelName"))
    credit_tag = seller_do.get("idleFishCreditTag") or {}
    if isinstance(credit_tag, dict) and credit_tag.get("text"):
        return str(credit_tag.get("text"))
    for tag in seller_do.get("sellerInfoTags") or []:
        if isinstance(tag, dict) and tag.get("text"):
            return str(tag.get("text"))
    return ""


async def update_xianyu_item_from_detail(detail_data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize and persist a Xianyu item from `mtop.taobao.idle.pc.detail` data."""
    item_do = detail_data.get("itemDO") or {}
    seller_do = detail_data.get("sellerDO") or {}
    item_id = str(item_do.get("itemId") or "").strip()
    if not item_id:
        return {}

    image_urls = _extract_image_urls(item_do)
    cpv_tags = _extract_cpv_tags(item_do)
    seller_id = str(seller_do.get("sellerId") or "")
    seller_nick = str(seller_do.get("nick") or "")

    save_item: Dict[str, Any] = {
        "item_id": item_id,
        "title": str(item_do.get("title") or ""),
        "desc": str(item_do.get("desc") or ""),
        "sold_price": str(item_do.get("soldPrice") or ""),
        "original_price": str(item_do.get("originalPrice") or ""),
        "transport_fee": str(item_do.get("transportFee") or ""),
        "item_status": str(item_do.get("itemStatusStr") or ""),
        "category_id": str(item_do.get("categoryId") or ""),
        "browse_count": int(item_do.get("browseCnt") or 0),
        "want_count": int(item_do.get("wantCnt") or 0),
        "collect_count": int(item_do.get("collectCnt") or 0),
        "gmt_create": item_do.get("gmtCreate") or 0,
        "create_date": str(item_do.get("GMT_CREATE_DATE_KEY") or ""),
        "cpv_tags": ",".join(cpv_tags),
        "image_list": ",".join(image_urls),
        "cover_url": image_urls[0] if image_urls else "",
        "item_url": f"https://www.goofish.com/item?id={item_id}",
        "seller_hash": anonymize_user_id(seller_id) if seller_id else "",
        "seller_nickname": mask_nickname(seller_nick) if seller_nick else "",
        "seller_city": str(seller_do.get("city") or seller_do.get("publishCity") or ""),
        "seller_reg_days": int(seller_do.get("userRegDay") or 0),
        "seller_sold_num": int(seller_do.get("hasSoldNumInteger") or 0),
        "seller_item_count": int(seller_do.get("itemCount") or 0),
        "seller_good_ratio": str(seller_do.get("newGoodRatioRate") or ""),
        "seller_reply_ratio_24h": str(seller_do.get("replyRatio24h") or ""),
        "seller_reply_interval": str(seller_do.get("replyInterval") or ""),
        "seller_credit": _extract_credit_label(seller_do),
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    utils.logger.info(
        f"[store.xianyu.update_xianyu_item_from_detail] xianyu item {item_id}: {save_item.get('title')[:40]}"
    )
    await XianyuStoreFactory.create_store().store_content(save_item)
    return save_item


async def update_xianyu_item_from_search(search_entry: Dict[str, Any]) -> Dict[str, Any]:
    """Fallback normalization from `mtop.taobao.idlemtopsearch.pc.search` resultList item."""
    main = ((search_entry.get("data") or {}).get("item") or {}).get("main") or {}
    ex = main.get("exContent") or {}
    detail_params = ex.get("detailParams") or {}
    args = (main.get("clickParam") or {}).get("args") or {}

    item_id = str(detail_params.get("itemId") or args.get("item_id") or args.get("id") or "").strip()
    if not item_id:
        return {}

    pic_url = str(ex.get("picUrl") or "")
    seller_nick = str(detail_params.get("userNick") or "")
    seller_id = str(args.get("seller_id") or "")

    save_item: Dict[str, Any] = {
        "item_id": item_id,
        "title": str(detail_params.get("title") or ex.get("title") or "").split("\n")[0],
        "desc": str(detail_params.get("title") or ""),
        "sold_price": str(detail_params.get("soldPrice") or args.get("price") or ""),
        "original_price": "",
        "transport_fee": "",
        "item_status": "",
        "category_id": str(args.get("catId") or args.get("cCatId") or ""),
        "browse_count": 0,
        "want_count": int(args.get("wantNum") or 0),
        "collect_count": 0,
        "gmt_create": int(args.get("publishTime") or 0),
        "create_date": "",
        "cpv_tags": str(args.get("tagname") or ""),
        "image_list": pic_url,
        "cover_url": pic_url,
        "item_url": f"https://www.goofish.com/item?id={item_id}",
        "seller_hash": anonymize_user_id(seller_id) if seller_id else "",
        "seller_nickname": mask_nickname(seller_nick) if seller_nick else "",
        "seller_city": str(ex.get("area") or ""),
        "seller_reg_days": 0,
        "seller_sold_num": 0,
        "seller_item_count": 0,
        "seller_good_ratio": "",
        "seller_reply_ratio_24h": "",
        "seller_reply_interval": "",
        "seller_credit": "",
        "last_modify_ts": utils.get_current_timestamp(),
        "source_keyword": source_keyword_var.get(),
    }

    await XianyuStoreFactory.create_store().store_content(save_item)
    return save_item

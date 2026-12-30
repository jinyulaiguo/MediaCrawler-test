# -*- coding: utf-8 -*-
# Copyright (c) 2025 relakkes@gmail.com
#
# This file is part of MediaCrawler project.
# Repository: https://github.com/NanmiCoder/MediaCrawler/blob/main/api/services/crawler_manager.py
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
import os
import signal
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..schemas import CrawlerStartRequest, EngineEnum, LogEntry, PlatformEnum
from .task_store import TaskStore

SUPPORTED_EGO_LITE_PLATFORMS = {
    PlatformEnum.XHS.value,
    PlatformEnum.DOUYIN.value,
    PlatformEnum.XIANYU.value,
    PlatformEnum.BOSS.value,
    PlatformEnum.X.value,
    PlatformEnum.REDDIT.value,
    PlatformEnum.CWS.value,
    PlatformEnum.G2.value,
}
ONLY_EGO_LITE_PLATFORMS = {
    PlatformEnum.XIANYU.value,
    PlatformEnum.BOSS.value,
    PlatformEnum.X.value,
    PlatformEnum.REDDIT.value,
    PlatformEnum.CWS.value,
    PlatformEnum.G2.value,
}
DIRECT_API_PLATFORMS = {
    PlatformEnum.APPSTORE.value,
}


class CrawlerManager:
    """Multi-platform parallel, per-platform queued crawler task manager."""

    def __init__(self, task_store: Optional[TaskStore] = None):
        self._lock = asyncio.Lock()
        self.task_store = task_store or TaskStore()
        self._project_root = Path(__file__).parent.parent.parent

        self._platform_queues: Dict[str, List[str]] = {}
        self._platform_running: Dict[str, Optional[str]] = {}
        self._processes: Dict[str, subprocess.Popen] = {}
        self._read_tasks: Dict[str, asyncio.Task] = {}
        self._task_logs: Dict[str, List[LogEntry]] = {}

        self._log_id = 0
        self._logs: List[LogEntry] = []
        self._log_queue: Optional[asyncio.Queue] = None

    @property
    def process(self) -> Optional[subprocess.Popen]:
        """Compatibility helper returning any currently active subprocess."""
        for proc in self._processes.values():
            if proc.poll() is None:
                return proc
        return None

    @property
    def logs(self) -> List[LogEntry]:
        return self._logs

    def get_logs(self, task_id: Optional[str] = None, limit: int = 100) -> List[LogEntry]:
        source = self._task_logs.get(task_id, []) if task_id else self._logs
        return source[-limit:] if limit > 0 else list(source)

    def get_log_queue(self) -> asyncio.Queue:
        if self._log_queue is None:
            self._log_queue = asyncio.Queue()
        return self._log_queue

    def _create_log_entry(
        self,
        message: str,
        level: str = "info",
        task_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> LogEntry:
        self._log_id += 1
        entry = LogEntry(
            id=self._log_id,
            timestamp=datetime.now().strftime("%H:%M:%S"),
            level=level,  # type: ignore[arg-type]
            message=message,
            task_id=task_id,
            platform=platform,
        )
        self._logs.append(entry)
        if len(self._logs) > 500:
            self._logs = self._logs[-500:]

        if task_id:
            bucket = self._task_logs.setdefault(task_id, [])
            bucket.append(entry)
            if len(bucket) > 500:
                self._task_logs[task_id] = bucket[-500:]
        return entry

    async def _push_log(self, entry: LogEntry) -> None:
        if self._log_queue is not None:
            try:
                self._log_queue.put_nowait(entry)
            except asyncio.QueueFull:
                pass

    async def _emit_log(
        self,
        message: str,
        level: str = "info",
        task_id: Optional[str] = None,
        platform: Optional[str] = None,
    ) -> None:
        entry = self._create_log_entry(message, level=level, task_id=task_id, platform=platform)
        await self._push_log(entry)

    @staticmethod
    def _parse_log_level(line: str) -> str:
        line_upper = line.upper()
        if "ERROR" in line_upper or "FAILED" in line_upper:
            return "error"
        if "WARNING" in line_upper or "WARN" in line_upper:
            return "warning"
        if "SUCCESS" in line_upper or "完成" in line or "成功" in line:
            return "success"
        if "DEBUG" in line_upper:
            return "debug"
        return "info"

    async def submit_tasks(self, config: CrawlerStartRequest) -> List[Dict[str, Any]]:
        """Split multi-platform request into per-platform queued tasks and dispatch."""
        platforms = config.resolved_platforms()
        created: List[Dict[str, Any]] = []

        async with self._lock:
            if self._log_queue is None:
                self._log_queue = asyncio.Queue()

            for plat in platforms:
                per_cfg = config.model_copy(update={"platform": plat, "platforms": [plat]})
                task = self.task_store.create_task(
                    platform=plat.value,
                    engine=per_cfg.engine.value,
                    crawler_type=per_cfg.crawler_type.value,
                    keywords=per_cfg.keywords or per_cfg.specified_ids or per_cfg.creator_ids or "",
                    config=per_cfg.model_dump(mode="json"),
                    status="queued",
                )
                task_id = task["id"]
                self._platform_queues.setdefault(plat.value, []).append(task_id)
                await self._emit_log(
                    f"[{plat.value}] 任务已加入队列 ({per_cfg.engine.value}): {task_id}",
                    level="info",
                    task_id=task_id,
                    platform=plat.value,
                )
                await self._dispatch_platform_locked(plat.value)
                latest = self.task_store.get_task(task_id)
                created.append(latest or task)

        return created

    async def start(self, config: CrawlerStartRequest) -> bool:
        """Backward-compatible single-call start wrapper."""
        tasks = await self.submit_tasks(config)
        return len(tasks) > 0

    async def start_existing_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Manually enqueue a stopped/completed/failed task again."""
        async with self._lock:
            task = self.task_store.get_task(task_id)
            if not task:
                return None
            if task["status"] in ("running", "stopping", "queued"):
                return task

            self._task_logs[task_id] = []
            self.task_store.update_task(
                task_id,
                status="queued",
                started_at=None,
                finished_at=None,
                error_message=None,
            )
            plat = task["platform"]
            queue = self._platform_queues.setdefault(plat, [])
            if task_id not in queue:
                queue.append(task_id)

            await self._emit_log(
                f"[{plat}] 已手动重新加入队列: {task_id}",
                level="info",
                task_id=task_id,
                platform=plat,
            )
            await self._dispatch_platform_locked(plat)
            return self.task_store.get_task(task_id)

    async def _dispatch_platform_locked(self, platform: str) -> None:
        """Start next queued task for `platform` if no task is currently running on it."""
        if self._platform_running.get(platform):
            return

        queue = self._platform_queues.get(platform, [])
        while queue:
            next_id = queue.pop(0)
            task = self.task_store.get_task(next_id)
            if not task or task["status"] != "queued":
                continue

            cfg = CrawlerStartRequest.model_validate(task["config"])
            if platform not in DIRECT_API_PLATFORMS:
                if platform in ONLY_EGO_LITE_PLATFORMS and cfg.engine != EngineEnum.EGO_LITE:
                    msg = f"平台 {platform} 仅支持 ego-lite 引擎，请切换为 ego-lite 后重试"
                    self.task_store.update_task(
                        next_id,
                        status="failed",
                        finished_at=datetime.now().isoformat(),
                        error_message=msg,
                    )
                    await self._emit_log(msg, level="error", task_id=next_id, platform=platform)
                    continue
                if cfg.engine == EngineEnum.EGO_LITE and platform not in SUPPORTED_EGO_LITE_PLATFORMS:
                    msg = f"平台 {platform} 的 ego-lite 适配器正在排期开发中，暂请使用原生引擎或小红书 ego-lite"
                    self.task_store.update_task(
                        next_id,
                        status="failed",
                        finished_at=datetime.now().isoformat(),
                        error_message=msg,
                    )
                    await self._emit_log(msg, level="error", task_id=next_id, platform=platform)
                    continue

            cmd = self._build_command(cfg, platform)
            await self._emit_log(
                f"[{platform}] 启动任务 {next_id}: {' '.join(cmd)}",
                level="info",
                task_id=next_id,
                platform=platform,
            )

            try:
                proc = self._spawn_subprocess(cmd)
            except Exception as exc:
                err_msg = f"Failed to start crawler: {exc}"
                self.task_store.update_task(
                    next_id,
                    status="failed",
                    finished_at=datetime.now().isoformat(),
                    error_message=err_msg,
                )
                await self._emit_log(err_msg, level="error", task_id=next_id, platform=platform)
                continue

            self._platform_running[platform] = next_id
            self._processes[next_id] = proc
            self.task_store.update_task(
                next_id,
                status="running",
                started_at=datetime.now().isoformat(),
                error_message=None,
            )
            await self._emit_log(
                f"[{platform}] 任务运行中 (engine={cfg.engine.value}, type={cfg.crawler_type.value})",
                level="success",
                task_id=next_id,
                platform=platform,
            )
            self._read_tasks[next_id] = asyncio.create_task(self._read_output(next_id, platform))
            break

    def _spawn_subprocess(self, cmd: List[str]) -> subprocess.Popen:
        return subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            bufsize=1,
            cwd=str(self._project_root),
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )

    async def stop(self, task_id: Optional[str] = None) -> bool:
        """Stop a specific task (queued or running) or all active tasks when task_id is None."""
        async with self._lock:
            if task_id:
                return await self._stop_single_locked(task_id)

            targets = set(self._processes.keys())
            for q in self._platform_queues.values():
                targets.update(q)

            if not targets:
                return False

            stopped_any = False
            for tid in list(targets):
                if await self._stop_single_locked(tid):
                    stopped_any = True
            return stopped_any

    async def _stop_single_locked(self, task_id: str) -> bool:
        task = self.task_store.get_task(task_id)
        if not task:
            return False

        platform = task["platform"]
        queue = self._platform_queues.get(platform, [])
        if task_id in queue and self._platform_running.get(platform) != task_id:
            queue.remove(task_id)
            self.task_store.update_task(
                task_id,
                status="stopped",
                finished_at=datetime.now().isoformat(),
                error_message="用户取消排队",
            )
            await self._emit_log(
                f"[{platform}] 已取消排队任务 {task_id}",
                level="warning",
                task_id=task_id,
                platform=platform,
            )
            return True

        proc = self._processes.get(task_id)
        if not proc or proc.poll() is not None:
            return False

        self.task_store.update_task(task_id, status="stopping")
        await self._emit_log(
            f"[{platform}] 正在停止任务 {task_id}...",
            level="warning",
            task_id=task_id,
            platform=platform,
        )

        read_task = self._read_tasks.pop(task_id, None)
        if read_task:
            read_task.cancel()

        try:
            proc.send_signal(signal.SIGTERM)
            for _ in range(30):
                if proc.poll() is not None:
                    break
                await asyncio.sleep(0.5)
            if proc.poll() is None:
                await self._emit_log(
                    f"[{platform}] 任务未响应 SIGTERM，发送 SIGKILL...",
                    level="warning",
                    task_id=task_id,
                    platform=platform,
                )
                proc.kill()
        except Exception as exc:
            await self._emit_log(
                f"[{platform}] 停止任务异常: {exc}",
                level="error",
                task_id=task_id,
                platform=platform,
            )

        self._processes.pop(task_id, None)
        if self._platform_running.get(platform) == task_id:
            self._platform_running[platform] = None

        self.task_store.update_task(
            task_id,
            status="stopped",
            finished_at=datetime.now().isoformat(),
            error_message="用户手动停止",
        )
        await self._emit_log(
            f"[{platform}] 任务已停止 {task_id}",
            level="info",
            task_id=task_id,
            platform=platform,
        )
        await self._dispatch_platform_locked(platform)
        return True

    def list_tasks(self, limit: int = 100) -> List[Dict[str, Any]]:
        return self.task_store.list_tasks(limit=limit)

    def delete_task(self, task_id: str) -> bool:
        deleted = self.task_store.delete_task(task_id)
        if deleted:
            self._task_logs.pop(task_id, None)
        return deleted

    def get_status(self) -> Dict[str, Any]:
        running_platforms = [p for p, tid in self._platform_running.items() if tid]
        queued_count = sum(len(q) for q in self._platform_queues.values())
        running_count = len(running_platforms)

        first_task = None
        if running_platforms:
            first_tid = self._platform_running.get(running_platforms[0])
            if first_tid:
                first_task = self.task_store.get_task(first_tid)

        return {
            "status": "running" if running_count > 0 else "idle",
            "platform": first_task["platform"] if first_task else None,
            "crawler_type": first_task["crawler_type"] if first_task else None,
            "started_at": first_task["started_at"] if first_task else None,
            "error_message": None,
            "running_count": running_count,
            "queued_count": queued_count,
            "running_platforms": running_platforms,
        }

    @staticmethod
    def _append_delay_args(cmd: List[str], config: CrawlerStartRequest) -> List[str]:
        if config.min_delay_sec is not None:
            cmd.extend(["--min-delay", str(config.min_delay_sec)])
        if config.max_delay_sec is not None:
            cmd.extend(["--max-delay", str(config.max_delay_sec)])
        return cmd

    def _build_command(self, config: CrawlerStartRequest, platform: str) -> List[str]:
        if platform == PlatformEnum.APPSTORE.value:
            mode = "detail" if config.crawler_type.value == "detail" else "search"
            cmd = [
                "uv",
                "run",
                "python",
                "run_appstore_agent.py",
                "--mode",
                mode,
                "--save-option",
                config.save_option.value,
                "--country",
                config.appstore_country or "us",
                "--rating",
                config.appstore_rating or "1_3",
                "--sort-by",
                config.appstore_sort or "mostrecent",
                "--min-len",
                str(max(0, int(config.appstore_min_len or 0))),
            ]
            if mode == "detail":
                cmd.extend(["--specified-ids", config.specified_ids or ""])
            else:
                cmd.extend(["--keywords", config.keywords or ""])
            if config.max_notes_count is not None:
                cmd.extend(["--max-notes", str(config.max_notes_count)])
            return self._append_delay_args(cmd, config)

        if config.engine == EngineEnum.EGO_LITE and platform in SUPPORTED_EGO_LITE_PLATFORMS:
            script_map = {
                PlatformEnum.XHS.value: "run_xhs_ego_agent.py",
                PlatformEnum.DOUYIN.value: "run_dy_ego_agent.py",
                PlatformEnum.XIANYU.value: "run_xy_ego_agent.py",
                PlatformEnum.BOSS.value: "run_boss_ego_agent.py",
                PlatformEnum.X.value: "run_x_ego_agent.py",
                PlatformEnum.REDDIT.value: "run_reddit_ego_agent.py",
                PlatformEnum.CWS.value: "run_cws_ego_agent.py",
                PlatformEnum.G2.value: "run_g2_ego_agent.py",
            }
            script_name = script_map[platform]
            if platform == PlatformEnum.G2.value:
                mode = "detail" if config.crawler_type.value == "detail" else "search"
                cmd = [
                    "uv",
                    "run",
                    "python",
                    script_name,
                    "--mode",
                    mode,
                    "--save-option",
                    config.save_option.value,
                    "--rating",
                    config.g2_rating or "1_3",
                    "--sort-by",
                    config.g2_sort or "most_recent",
                    "--min-len",
                    str(max(0, int(config.g2_min_len or 0))),
                ]
                if mode == "detail":
                    cmd.extend(["--specified-ids", config.specified_ids or ""])
                else:
                    cmd.extend(["--keywords", config.keywords or ""])
                if config.max_notes_count is not None:
                    cmd.extend(["--max-notes", str(config.max_notes_count)])
                return self._append_delay_args(cmd, config)
            if platform == PlatformEnum.CWS.value:
                mode = "detail" if config.crawler_type.value == "detail" else "search"
                cmd = [
                    "uv",
                    "run",
                    "python",
                    script_name,
                    "--mode",
                    mode,
                    "--save-option",
                    config.save_option.value,
                    "--lang",
                    config.cws_lang or "en",
                    "--rating",
                    config.cws_rating or "1_3",
                    "--sort-by",
                    config.cws_sort or "recent",
                    "--min-len",
                    str(max(0, int(config.cws_min_len or 0))),
                ]
                if mode == "detail":
                    cmd.extend(["--specified-ids", config.specified_ids or ""])
                else:
                    cmd.extend(["--keywords", config.keywords or ""])
                if config.max_notes_count is not None:
                    cmd.extend(["--max-notes", str(config.max_notes_count)])
                return self._append_delay_args(cmd, config)
            cmd = [
                "uv",
                "run",
                "python",
                script_name,
                "--keywords",
                config.keywords or "",
                "--save-option",
                config.save_option.value,
            ]
            self._append_delay_args(cmd, config)
            if config.max_notes_count is not None:
                cmd.extend(["--max-notes", str(config.max_notes_count)])
            if platform == PlatformEnum.XIANYU.value:
                cmd.extend(["--sort-type", config.xy_sort_type or "default"])
                if config.xy_price_min:
                    cmd.extend(["--price-min", config.xy_price_min])
                if config.xy_price_max:
                    cmd.extend(["--price-max", config.xy_price_max])
                if config.xy_quick_tags:
                    cmd.extend(["--quick-tags", config.xy_quick_tags])
                return cmd
            if platform == PlatformEnum.BOSS.value:
                cmd.extend(["--city", config.boss_city or "100010000"])
                cmd.extend(["--job-type", config.boss_job_type or "0"])
                cmd.extend(["--salary", config.boss_salary or "0"])
                cmd.extend(["--experience", config.boss_experience or "0"])
                cmd.extend(["--degree", config.boss_degree or "0"])
                cmd.extend(["--scale", config.boss_scale or "0"])
                cmd.extend(["--stage", config.boss_stage or "0"])
                return cmd
            if platform == PlatformEnum.X.value:
                if not config.enable_comments:
                    cmd.append("--no-comments")
                cmd.extend(["--sort-tab", config.x_sort_tab or "top"])
                cmd.extend(["--lang", config.x_lang or "all"])
                if config.x_min_faves > 0:
                    cmd.extend(["--min-faves", str(config.x_min_faves)])
                if config.x_min_retweets > 0:
                    cmd.extend(["--min-retweets", str(config.x_min_retweets)])
                if config.x_since:
                    cmd.extend(["--since", config.x_since])
                if config.x_until:
                    cmd.extend(["--until", config.x_until])
                return cmd
            if platform == PlatformEnum.REDDIT.value:
                if not config.enable_comments:
                    cmd.append("--no-comments")
                if config.enable_sub_comments:
                    cmd.append("--enable-sub-comments")
                cmd.extend(["--sort", config.reddit_sort or "relevance"])
                cmd.extend(["--time-range", config.reddit_time_range or "all"])
                if config.reddit_subreddit:
                    cmd.extend(["--subreddit", config.reddit_subreddit])
                return cmd
            if not config.enable_comments:
                cmd.append("--no-comments")
            if not config.enable_sub_comments:
                cmd.append("--no-sub-comments")
            if config.enable_media:
                cmd.append("--enable-media")
            if platform == PlatformEnum.XHS.value:
                cmd.extend(["--sort-type", config.xhs_sort_type or "general"])
                cmd.extend(["--note-type", config.xhs_note_type or "all"])
                cmd.extend(["--publish-time", config.xhs_publish_time or "all"])
                cmd.extend(["--search-scope", config.xhs_search_scope or "all"])
                cmd.extend(["--location", config.xhs_location or "all"])
            elif platform == PlatformEnum.DOUYIN.value:
                cmd.extend(["--sort-type", config.dy_sort_type or "0"])
                cmd.extend(["--publish-time", config.dy_publish_time or "0"])
                cmd.extend(["--duration", config.dy_duration or "all"])
                cmd.extend(["--search-scope", config.dy_search_scope or "all"])
                cmd.extend(["--content-type", config.dy_content_type or "all"])
            return cmd

        cmd = ["uv", "run", "python", "main.py"]
        cmd.extend(["--platform", platform])
        cmd.extend(["--lt", config.login_type.value])
        cmd.extend(["--type", config.crawler_type.value])
        cmd.extend(["--save_data_option", config.save_option.value])

        if config.crawler_type.value == "search" and config.keywords:
            cmd.extend(["--keywords", config.keywords])
        elif config.crawler_type.value == "detail" and config.specified_ids:
            cmd.extend(["--specified_id", config.specified_ids])
        elif config.crawler_type.value == "creator" and config.creator_ids:
            cmd.extend(["--creator_id", config.creator_ids])

        if config.start_page != 1:
            cmd.extend(["--start", str(config.start_page)])

        cmd.extend(["--get_comment", "true" if config.enable_comments else "false"])
        cmd.extend(["--get_sub_comment", "true" if config.enable_sub_comments else "false"])
        cmd.extend(["--get_media", "true" if config.enable_media else "false"])

        if config.max_notes_count is not None:
            cmd.extend(["--crawler_max_notes_count", str(config.max_notes_count)])
        if config.max_comments_count is not None:
            cmd.extend(["--max_comments_count_singlenotes", str(config.max_comments_count)])
        if config.cookies:
            cmd.extend(["--cookies", config.cookies])

        if platform == PlatformEnum.XHS.value:
            cmd.extend(["--sort_type", config.xhs_sort_type or "general"])
            cmd.extend(["--xhs_note_type", config.xhs_note_type or "all"])
            cmd.extend(["--xhs_publish_time", config.xhs_publish_time or "all"])
            cmd.extend(["--xhs_search_scope", config.xhs_search_scope or "all"])
            cmd.extend(["--xhs_location", config.xhs_location or "all"])

        cmd.extend(["--headless", "true" if config.headless else "false"])
        return cmd

    async def _read_output(self, task_id: str, platform: str) -> None:
        loop = asyncio.get_running_loop()
        proc = self._processes.get(task_id)
        if not proc:
            return

        try:
            while proc.poll() is None:
                if not proc.stdout:
                    await asyncio.sleep(0.1)
                    continue
                line = await loop.run_in_executor(None, proc.stdout.readline)
                if line:
                    cleaned = line.strip()
                    if cleaned:
                        await self._emit_log(
                            cleaned,
                            level=self._parse_log_level(cleaned),
                            task_id=task_id,
                            platform=platform,
                        )
                else:
                    await asyncio.sleep(0.05)

            if proc.stdout:
                remaining = await loop.run_in_executor(None, proc.stdout.read)
                if remaining:
                    for raw in remaining.strip().split("\n"):
                        cleaned = raw.strip()
                        if cleaned:
                            await self._emit_log(
                                cleaned,
                                level=self._parse_log_level(cleaned),
                                task_id=task_id,
                                platform=platform,
                            )

            exit_code = proc.returncode if proc.returncode is not None else -1
            async with self._lock:
                # If user already stopped this task, don't overwrite status.
                task = self.task_store.get_task(task_id)
                if task and task["status"] == "running":
                    if exit_code == 0:
                        self.task_store.update_task(
                            task_id,
                            status="completed",
                            finished_at=datetime.now().isoformat(),
                        )
                        await self._emit_log(
                            f"[{platform}] 任务完成 ({task_id})",
                            level="success",
                            task_id=task_id,
                            platform=platform,
                        )
                    else:
                        err = f"Crawler exited with code: {exit_code}"
                        self.task_store.update_task(
                            task_id,
                            status="failed",
                            finished_at=datetime.now().isoformat(),
                            error_message=err,
                        )
                        await self._emit_log(
                            f"[{platform}] {err}",
                            level="warning",
                            task_id=task_id,
                            platform=platform,
                        )

                self._processes.pop(task_id, None)
                self._read_tasks.pop(task_id, None)
                if self._platform_running.get(platform) == task_id:
                    self._platform_running[platform] = None
                await self._dispatch_platform_locked(platform)

        except asyncio.CancelledError:
            pass
        except Exception as exc:
            await self._emit_log(
                f"[{platform}] 读取日志异常: {exc}",
                level="error",
                task_id=task_id,
                platform=platform,
            )


# Global singleton
crawler_manager = CrawlerManager()

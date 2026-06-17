"""RPA 真人频率模拟控制器。

RPAController 在 RPA 自动化操作前后注入随机延迟、操作间隔与每日上限检查，
并对打字、滚动、鼠标移动等高频操作模拟真人节奏与轨迹，避免被平台判定为机器操作。

设计要点：
- 每日操作上限：单平台超过 DAILY_ACTION_LIMIT 后拒绝执行（返回 None 并记录告警）。
- 操作间隔：两次操作间至少 MIN_ACTION_INTERVAL 秒，并叠加 2-8 秒随机抖动。
- 人类模拟：打字逐字符 + 随机延迟；滚动分步 + 随机停顿；鼠标移动走贝塞尔曲线。
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


class RPAController:
    """RPA 真人频率模拟控制器。"""

    # 最小操作间隔（秒）
    MIN_ACTION_INTERVAL: float = 2.0
    # 最大操作间隔（秒）
    MAX_ACTION_INTERVAL: float = 8.0
    # 每日操作上限（按平台统计）
    DAILY_ACTION_LIMIT: int = 100

    def __init__(self) -> None:
        """初始化控制器，准备计数与时间戳字典。"""
        # 按平台统计每日操作数
        self._action_count: dict[str, int] = {}
        # 按平台记录上次操作时间戳（秒）
        self._last_action_time: dict[str, float] = {}

    async def execute_with_throttle(
        self,
        platform: str,
        action: Callable[..., Awaitable[Any]],
    ) -> Any:
        """在节流控制下执行 RPA 操作。

        执行前检查：
            1. 当日操作数是否超限（超限则拒绝执行，返回 None）。
            2. 距离上次操作是否满足最小间隔（不满足则等待补足）。
            3. 随机等待 2-8 秒（模拟真人节奏）。

        执行后更新计数与时间戳。

        Args:
            platform: 平台名称。
            action: 异步可调用对象（零参数）或已构造的协程。
                传入协程时直接 await；传入 callable 时先调用再 await 其返回值。

        Returns:
            action 的返回值；超限或异常时返回 None。
        """
        # 1. 检查每日上限
        if not self.check_daily_limit(platform):
            logger.warning(
                "RPAController 平台 %s 当日操作数已达上限 %d，拒绝执行",
                platform,
                self.DAILY_ACTION_LIMIT,
            )
            return None

        # 2. 检查操作间隔
        last_time = self._last_action_time.get(platform, 0.0)
        now = time.monotonic()
        elapsed = now - last_time
        if elapsed < self.MIN_ACTION_INTERVAL:
            wait = self.MIN_ACTION_INTERVAL - elapsed
            logger.debug(
                "RPAController 平台 %s 距上次操作仅 %.2fs，等待 %.2fs",
                platform,
                elapsed,
                wait,
            )
            await asyncio.sleep(wait)

        # 3. 随机延迟（模拟真人节奏）
        delay = await self.random_delay()
        logger.debug(
            "RPAController 平台 %s 随机等待 %.2fs 后执行",
            platform,
            delay,
        )

        # 4. 执行操作（兼容 callable 与协程两种调用方式）
        try:
            if callable(action):
                result = await action()
            else:
                # 已构造的协程 / awaitable
                result = await action
        except Exception as exc:  # noqa: BLE001
            logger.exception("RPAController 执行操作异常 platform=%s: %s", platform, exc)
            # 异常也更新时间戳，避免立即重试触发风控
            self._last_action_time[platform] = time.monotonic()
            return None

        # 5. 更新计数与时间戳
        self._action_count[platform] = self._action_count.get(platform, 0) + 1
        self._last_action_time[platform] = time.monotonic()
        return result

    async def random_delay(self) -> float:
        """返回 MIN_ACTION_INTERVAL 到 MAX_ACTION_INTERVAL 之间的随机值并等待。

        Returns:
            实际等待的秒数。
        """
        delay = random.uniform(self.MIN_ACTION_INTERVAL, self.MAX_ACTION_INTERVAL)
        await asyncio.sleep(delay)
        return delay

    def check_daily_limit(self, platform: str) -> bool:
        """检查当日操作数是否超限。

        Args:
            platform: 平台名称。

        Returns:
            True 表示未超限可继续；False 表示已达上限。
        """
        current = self._action_count.get(platform, 0)
        return current < self.DAILY_ACTION_LIMIT

    def reset_daily_count(self) -> None:
        """每日重置计数（由 Celery Beat 触发）。"""
        logger.info(
            "RPAController 重置每日计数，原状态: %s",
            self._action_count,
        )
        self._action_count.clear()

    def get_action_count(self, platform: str) -> int:
        """获取指定平台当日操作数（主要用于测试与监控）。"""
        return self._action_count.get(platform, 0)

    # ------------------------------------------------------------------
    # 人类模拟操作
    # ------------------------------------------------------------------
    async def human_like_typing(self, page: Any, selector: str, text: str) -> None:
        """模拟人类打字（逐字符 + 随机延迟）。

        Args:
            page: Playwright Page 对象（或同等接口的 mock）。
            selector: 输入框选择器。
            text: 待输入文本。
        """
        if not text:
            return
        # 先聚焦输入框
        try:
            element = await page.query_selector(selector)
            if element is not None:
                await element.click()
            else:
                # 兜底：直接 click selector
                await page.click(selector)
        except Exception as exc:  # noqa: BLE001
            logger.debug("human_like_typing 聚焦失败 selector=%s: %s", selector, exc)

        for char in text:
            try:
                await page.keyboard.type(char)
            except Exception as exc:  # noqa: BLE001
                logger.debug("human_like_typing 输入字符失败 char=%s: %s", char, exc)
                break
            # 每个字符间随机停顿 50-200ms
            await asyncio.sleep(random.uniform(0.05, 0.2))
        # 段落间偶尔停顿
        await asyncio.sleep(random.uniform(0.3, 0.8))

    async def human_like_scroll(self, page: Any, distance: int) -> None:
        """模拟人类滚动（分步 + 随机停顿）。

        Args:
            page: Playwright Page 对象。
            distance: 总滚动距离（像素，正向下负向上）。
        """
        if distance == 0:
            return
        # 分 3-6 步滚动
        steps = random.randint(3, 6)
        step_distance = distance / steps
        for _ in range(steps):
            try:
                await page.mouse.wheel(0, step_distance)
            except Exception as exc:  # noqa: BLE001
                # 兜底：用 evaluate 触发 scrollBy
                try:
                    await page.evaluate(
                        "window.scrollBy(0, arguments[0])", step_distance
                    )
                except Exception as inner_exc:  # noqa: BLE001
                    logger.debug(
                        "human_like_scroll 滚动失败 step=%s: %s",
                        step_distance,
                        inner_exc,
                    )
                    break
            # 每步随机停顿 200-800ms
            await asyncio.sleep(random.uniform(0.2, 0.8))

    async def human_like_mouse_move(self, page: Any, x: int, y: int) -> None:
        """模拟人类鼠标移动（贝塞尔曲线轨迹）。

        Args:
            page: Playwright Page 对象。
            x: 目标 x 坐标。
            y: 目标 y 坐标。
        """
        # 起点取页面中心附近随机位置（无法精确获取当前坐标，用随机起点）
        start_x = random.randint(100, 400)
        start_y = random.randint(100, 400)
        # 两个控制点（贝塞尔曲线）
        ctrl1_x = random.randint(min(start_x, x), max(start_x, x) + 50)
        ctrl1_y = random.randint(min(start_y, y), max(start_y, y) + 50)
        ctrl2_x = random.randint(min(start_x, x), max(start_x, x) + 50)
        ctrl2_y = random.randint(min(start_y, y), max(start_y, y) + 50)

        steps = random.randint(15, 30)
        for i in range(steps + 1):
            t = i / steps
            # 三次贝塞尔曲线
            px = (
                (1 - t) ** 3 * start_x
                + 3 * (1 - t) ** 2 * t * ctrl1_x
                + 3 * (1 - t) * t ** 2 * ctrl2_x
                + t ** 3 * x
            )
            py = (
                (1 - t) ** 3 * start_y
                + 3 * (1 - t) ** 2 * t * ctrl1_y
                + 3 * (1 - t) * t ** 2 * ctrl2_y
                + t ** 3 * y
            )
            try:
                await page.mouse.move(int(px), int(py))
            except Exception as exc:  # noqa: BLE001
                logger.debug("human_like_mouse_move 移动失败: %s", exc)
                break
            # 每步 10-40ms
            await asyncio.sleep(random.uniform(0.01, 0.04))

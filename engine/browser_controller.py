"""
browser_controller.py — 跨平台浏览器控制器
基于 Playwright，适用于任何 AI 编程环境
API 统一，不依赖 OpenClaw/Claude Code/Codex 等特定工具
"""
import asyncio, json, os, re
from typing import Optional, List, Dict

try:
    from playwright.async_api import async_playwright, Page, Browser
except ImportError:
    raise ImportError("请先安装 playwright: pip install playwright && playwright install chromium")


class BrowserController:
    """浏览器控制器 — 提供给策略层调用的统一 API"""

    # 常见输入框选择器（按优先级尝试）
    INPUT_SELECTORS = [
        "input[placeholder*='输入']",
        "input[placeholder*='消息']",
        "textarea",
        "[contenteditable='true']",
        "input[type='text']",
        "[class*=input]",
        "[class*=chat-input]",
        "[class*=message-input]",
    ]

    # 常见发送按钮选择器
    SEND_SELECTORS = [
        "button:has-text('发送')",
        "button:has-text('Send')",
        "[class*=send]",
        "button[type='submit']",
        "[class*=btn-send]",
    ]

    # 匹配按钮选择器
    MATCH_SELECTORS = [
        "button:has-text('开始匹配')",
        "button:has-text('匹配')",
        "button:has-text('Start')",
        "button:has-text('PLAY')",
        "[class*=match]",
    ]

    def __init__(self, config: dict = None):
        self.config = config or {}
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self._playwright = None

    async def start(self, headless: bool = None, viewport: list = None):
        """启动浏览器"""
        headless = headless if headless is not None else self.config.get("browser", {}).get("headless", False)
        viewport = viewport or self.config.get("browser", {}).get("viewport", [1280, 800])
        ua = self.config.get("browser", {}).get("user_agent")

        self._playwright = await async_playwright().start()
        self.browser = await self._playwright.chromium.launch(headless=headless)

        ctx_opts = {"viewport": {"width": viewport[0], "height": viewport[1]}}
        if ua:
            ctx_opts["user_agent"] = ua

        ctx = await self.browser.new_context(**ctx_opts)
        self.page = await ctx.new_page()
        print(f"[Browser] 已启动 (headless={headless}, viewport={viewport[0]}x{viewport[1]})")

    async def navigate(self, url: str):
        """导航到目标页面"""
        if not self.page:
            raise RuntimeError("浏览器未启动，请先调用 start()")
        await self.page.goto(url, wait_until="networkidle")
        print(f"[Browser] 已导航到 {url}")

    async def snapshot_text(self) -> str:
        """提取页面当前可见文本"""
        if not self.page:
            return ""
        text = await self.page.inner_text("body")
        return text[:10000]  # 限制10KB防溢出

    async def get_conversation(self) -> List[Dict]:
        """
        提取聊天对话内容
        返回: [{"role": "opponent"/"me"/"system", "text": "...", "time": "..."}]
        """
        if not self.page:
            return []

        messages = []
        html = await self.page.content()

        # 尝试按行解析常见聊天结构（适配多种图灵测试游戏）
        # 规则：UNKNOWN 开头的段落是对方，YOU 开头的是我
        lines = re.split(r'<p>|</p>|<div[^>]*>|</div>', html)

        current_role = None
        for line in lines:
            line = re.sub(r'<[^>]+>', '', line).strip()
            if not line:
                continue

            if line.startswith("UNKNOWN"):
                current_role = "opponent"
                content = line.replace("UNKNOWN_", "").strip()
                if content and len(content) < 100:
                    messages.append({"role": current_role, "text": content})
            elif line == "YOU" or line == "我":
                current_role = "me"
            elif current_role == "me" and len(line) < 200:
                messages.append({"role": current_role, "text": line})
                current_role = None

        # 备用：用段落标签提取
        if not messages:
            try:
                paras = await self.page.eval_on_selector_all(
                    "p, span, div[class*=message], div[class*=chat], [class*=msg]",
                    "els => els.map(el => ({text: el.textContent.trim(), cls: el.className}))"
                )
                for p in paras:
                    if p["text"] and len(p["text"]) < 200:
                        messages.append({"role": "unknown", "text": p["text"]})
            except Exception:
                pass

        return messages

    async def get_game_state(self) -> Dict:
        """
        获取当前游戏状态
        返回: {"time_left": int秒, "guess_unlocked": bool, "they_locked": bool,
               "i_locked": bool, "round_complete": bool, "in_match": bool}
        """
        if not self.page:
            return {"in_match": False}

        text = await self.page.inner_text("body")

        state = {
            "in_match": "CONNECTED WITH" in text or "UNKNOWN_" in text,
            "time_left": 0,
            "guess_unlocked": False,
            "they_locked": "一方已经锁定" in text or "对方已锁定" in text,
            "i_locked": False,
            "round_complete": "ROUND COMPLETE" in text or "揭晓结果" in text,
            "guess_buttons_available": False,
        }

        # 提取剩余时间
        time_match = re.search(r'TIME LEFT[：:]\s*(\d+):(\d+)', text)
        if time_match:
            mins, secs = int(time_match.group(1)), int(time_match.group(2))
            state["time_left"] = mins * 60 + secs
        time_match = re.search(r'DECISION LEFT[：:]\s*(\d+):(\d+)', text)
        if time_match:
            mins, secs = int(time_match.group(1)), int(time_match.group(2))
            state["time_left"] = mins * 60 + secs

        # 猜测按钮状态
        if "判定真人" in text:
            state["guess_buttons_available"] = True
            state["guess_unlocked"] = True
        if "判定 AI" in text:
            state["guess_buttons_available"] = True
            state["guess_unlocked"] = True
        if "H 判定真人" in text and "解锁" not in text.split("H 判定真人")[0][-20:]:
            state["guess_unlocked"] = True

        return state

    async def type_and_send(self, text: str):
        """在输入框输入文字并发送"""
        if not self.page:
            return False

        # 找输入框
        input_box = None
        for selector in self.INPUT_SELECTORS:
            try:
                input_box = await self.page.query_selector(selector)
                if input_box:
                    break
            except Exception:
                continue

        if not input_box:
            print("[Browser] 找不到输入框，尝试用 keyboard 输入")
            await self.page.keyboard.type(text)
            await self.page.keyboard.press("Enter")
            return True

        await input_box.click()
        await input_box.fill("")
        await input_box.type(text, delay=50)
        await asyncio.sleep(0.5)

        # 找发送按钮
        sent = False
        for selector in self.SEND_SELECTORS:
            try:
                btn = await self.page.query_selector(selector)
                if btn:
                    is_disabled = await btn.get_attribute("disabled")
                    if not is_disabled:
                        await btn.click()
                        sent = True
                        break
            except Exception:
                continue

        if not sent:
            await self.page.keyboard.press("Enter")

        print(f"[Browser] 已发送: {text}")
        return True

    async def click_by_text(self, text: str):
        """点击包含指定文字的按钮"""
        if not self.page:
            return False

        try:
            btn = await self.page.query_selector(f"button:has-text('{text}')")
            if btn:
                await btn.click()
                print(f"[Browser] 已点击: {text}")
                return True
        except Exception:
            pass

        # 备用：用 evaluate 找所有按钮
        try:
            await self.page.evaluate(f"""
                (() => {{
                    const btns = document.querySelectorAll('button');
                    for (const btn of btns) {{
                        if (btn.textContent.includes('{text}')) {{
                            btn.click();
                            return true;
                        }}
                    }}
                    return false;
                }})()
            """)
            print(f"[Browser] 已点击(JS): {text}")
            return True
        except Exception as e:
            print(f"[Browser] 找不到按钮: {text} ({e})")
            return False

    async def click_guess(self, guess: str):
        """点击判定按钮 'human' 或 'ai'"""
        label = "判定真人" if guess == "human" else "判定 AI"
        return await self.click_by_text(label)

    async def click_match(self):
        """点击开始匹配"""
        return await self.click_by_text("开始匹配")

    async def click_next_round(self):
        """点击下一局/再匹配"""
        for label in ["再匹配一局", "继续匹配", "再来一局", "再玩一次"]:
            if await self.click_by_text(label):
                return True
        return False

    async def screenshot(self, path: str = "game_state.png") -> str:
        """截图保存"""
        if not self.page:
            return ""
        await self.page.screenshot(path=path, full_page=False)
        print(f"[Browser] 截图已保存: {path}")
        return path

    async def wait_for_match(self, timeout: int = 120) -> bool:
        """等待匹配成功，最多等 timeout 秒"""
        if not self.page:
            return False

        for i in range(timeout):
            text = await self.page.inner_text("body")
            if "CONNECTED WITH" in text or "UNKNOWN_" in text:
                print(f"[Browser] 匹配成功（约{i}秒）")
                return True
            await asyncio.sleep(1)

        print(f"[Browser] 匹配超时（{timeout}秒）")
        return False

    async def wait_for_response(self, timeout: int = 60) -> bool:
        """等待对方回复，最多等 timeout 秒"""
        if not self.page:
            return False

        known_count = len(await self.get_conversation())
        for i in range(timeout):
            await asyncio.sleep(1)
            msgs = await self.get_conversation()
            if len(msgs) > known_count:
                print(f"[Browser] 收到新回复（约{i}秒）")
                return True

            state = await self.get_game_state()
            if state.get("they_locked") or state.get("round_complete"):
                return True

        return False

    async def get_match_result(self) -> Optional[Dict]:
        """获取本局结算结果"""
        if not self.page:
            return None

        text = await self.page.inner_text("body")
        result = {}

        if "判断正确" in text:
            result["correct"] = True
        elif "判断错误" in text:
            result["correct"] = False
        else:
            return None

        if "对方是AI" in text or "对方是AI 机器人" in text:
            result["actual_type"] = "ai"
        elif "对方是真人" in text:
            result["actual_type"] = "human"

        # 提取记录
        record_match = re.search(r'本机记录\s*(\d+)\s*/\s*(\d+)', text)
        if record_match:
            result["record"] = f"{record_match.group(1)}/{record_match.group(2)}"
            result["accuracy"] = f"{int(record_match.group(1))/int(record_match.group(2))*100:.0f}%"

        return result

    async def close(self):
        """关闭浏览器"""
        if self.browser:
            await self.browser.close()
        if self._playwright:
            await self._playwright.stop()
        print("[Browser] 已关闭")

    async def get_page_html(self) -> str:
        """获取页面源码（用于分析结构）"""
        if not self.page:
            return ""
        return await self.page.content()

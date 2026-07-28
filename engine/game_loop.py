"""
game_loop.py — 游戏主循环
支撑三种运行模式：interactive / auto / analyze

用法:
    python engine/game_loop.py --mode interactive
    python engine/game_loop.py --mode auto --strategy DefaultStrategy --rounds 10
    python engine/game_loop.py --mode analyze
"""
import asyncio, json, os, sys, argparse, importlib, inspect
from datetime import datetime
from typing import Optional

# 确保项目根目录在 sys.path 中
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from engine.browser_controller import BrowserController
from engine.strategy_base import StrategyBase, DefaultStrategy


class GameLoop:
    """游戏主循环"""

    def __init__(self, config_path: str = None):
        self.config = self._load_config(config_path)
        self.browser: Optional[BrowserController] = None
        self.strategy: Optional[StrategyBase] = None
        self.mode = "interactive"
        self.max_rounds = 0
        self.round_count = 0

    def _load_config(self, path: Optional[str]) -> dict:
        """加载配置"""
        import yaml
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}

    def _load_strategy(self, strategy_name: str) -> StrategyBase:
        """按名称加载策略类"""
        # 1. 尝试从 strategies/ 目录加载自定义策略
        strategy_dir = os.path.join(PROJECT_ROOT, "strategies")
        for f in os.listdir(strategy_dir):
            if f.endswith("_strategy.py") and not f.startswith("_"):
                module_name = f"strategies.{f[:-3]}"
                try:
                    module = importlib.import_module(module_name)
                    for name, cls in inspect.getmembers(module, inspect.isclass):
                        if (name.endswith("Strategy") and name != "StrategyBase"
                                and issubclass(cls, StrategyBase) and name == strategy_name):
                            print(f"[GameLoop] 加载自定义策略: {name}")
                            return cls()
                except Exception as e:
                    print(f"[GameLoop] 加载 {module_name} 失败: {e}")

        # 2. 尝试从 engine.strategy_base 加载内置策略
        if strategy_name == "DefaultStrategy":
            return DefaultStrategy()

        # 3. 回退
        print(f"[GameLoop] 未找到策略 {strategy_name}，使用 DefaultStrategy")
        return DefaultStrategy()

    async def run_interactive(self, strategy_name: str = "DefaultStrategy"):
        """交互模式 — 每轮让用户决定回复"""
        self.mode = "interactive"
        self.strategy = self._load_strategy(strategy_name)
        self.browser = BrowserController(self.config)

        await self.browser.start(
            headless=self.config.get("browser", {}).get("headless", False)
        )

        game_url = self.config.get("game", {}).get("url", "https://anyanygame.com/turing-test")
        await self.browser.navigate(game_url)

        print("\n" + "=" * 50)
        print("交互模式 — 输入 'q' 退出，'h' 猜真人，'a' 猜AI")
        print("=" * 50)

        while True:
            # 等待匹配
            print("\n[GameLoop] 等待匹配...")
            await self.browser.click_match()
            matched = await self.browser.wait_for_match(timeout=120)

            if not matched:
                print("[GameLoop] 匹配超时，重试...")
                continue

            self.strategy.on_match_start()
            self.round_count += 1
            print(f"\n--- 第 {self.round_count} 局 ---")

            # 游戏主循环
            while True:
                game_state = await self.browser.get_game_state()

                if game_state.get("round_complete"):
                    result = await self.browser.get_match_result()
                    if result:
                        print(f"\n结果: {'✅ 正确' if result.get('correct') else '❌ 错误'}")
                        print(f"对方是: {result.get('actual_type', '未知')}")
                        self.strategy.on_match_end(result)
                    break

                # 显示当前对话
                conv = await self.browser.get_conversation()
                print("\n--- 对话 ---")
                for msg in conv:
                    role = msg.get("role", "?").ljust(10)
                    print(f"  [{role}] {msg.get('text', '')}")
                print("---")

                # 如果猜测按钮可用，问用户
                if game_state.get("guess_buttons_available"):
                    cmd = input("[你] 输入回复 / h(真人) / a(AI) / s(截图) / q(退出): ").strip()

                    if cmd == "q":
                        await self.browser.close()
                        return
                    elif cmd == "h":
                        await self.browser.click_guess("human")
                        await asyncio.sleep(3)
                        continue
                    elif cmd == "a":
                        await self.browser.click_guess("ai")
                        await asyncio.sleep(3)
                        continue
                    elif cmd == "s":
                        await self.browser.screenshot(f"records/screenshots/round_{self.round_count}.png")
                        continue
                    elif cmd:
                        await self.browser.type_and_send(cmd)
                        await asyncio.sleep(3)
                        continue
                else:
                    cmd = input("[你] 输入回复 / s(截图) / w(等待5秒) / q(退出): ").strip()
                    if cmd == "q":
                        await self.browser.close()
                        return
                    elif cmd == "s":
                        await self.browser.screenshot(f"records/screenshots/round_{self.round_count}.png")
                    elif cmd == "w":
                        await asyncio.sleep(5)
                    elif cmd:
                        await self.browser.type_and_send(cmd)
                        await asyncio.sleep(2)

            # 下一局
            await self.browser.click_next_round()
            await asyncio.sleep(2)

    async def run_auto(self, strategy_name: str = "DefaultStrategy", rounds: int = 10):
        """自动模式 — 策略驱动"""
        self.mode = "auto"
        self.max_rounds = rounds
        self.strategy = self._load_strategy(strategy_name)
        self.browser = BrowserController(self.config)

        await self.browser.start(
            headless=self.config.get("browser", {}).get("headless", False)
        )

        game_url = self.config.get("game", {}).get("url", "https://anyanygame.com/turing-test")
        await self.browser.navigate(game_url)

        rounds_played = 0
        while rounds_played < rounds:
            print(f"\n[Auto] 第 {rounds_played + 1}/{rounds} 局 — 等待匹配...")
            await self.browser.click_match()
            matched = await self.browser.wait_for_match(timeout=120)

            if not matched:
                print("[Auto] 匹配超时，重试...")
                continue

            self.strategy.on_match_start()
            rounds_played += 1
            opponent = "?"

            # 对局循环
            for turn in range(30):  # 最多30轮对话
                await asyncio.sleep(3)
                game_state = await self.browser.get_game_state()

                if game_state.get("round_complete"):
                    result = await self.browser.get_match_result()
                    if result:
                        self.strategy.on_match_end(result)
                    break

                conv = await self.browser.get_conversation()

                # 调用策略决策
                try:
                    decision = self.strategy.decide(conv, game_state)
                except Exception as e:
                    print(f"[Auto] 策略出错: {e}")
                    decision = {"action": "wait"}

                if decision["action"] == "reply":
                    await self.browser.type_and_send(decision.get("text", "嗯"))
                elif decision["action"] == "guess":
                    guess = decision.get("guess", "human")
                    await self.browser.click_guess(guess)
                else:
                    pass  # wait

                await asyncio.sleep(2)

            await self.browser.click_next_round()
            await asyncio.sleep(3)

        print(f"\n[Auto] 完成 {rounds_played} 局")
        await self.browser.close()

    def run_analyze(self):
        """分析模式 — 查看历史记录"""
        log_file = os.path.join(PROJECT_ROOT, "records", "match_log.jsonl")

        if not os.path.exists(log_file):
            print("没有对战记录")
            return

        matches = []
        with open(log_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        matches.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

        total = len(matches)
        if total == 0:
            print("没有对战记录")
            return

        correct = sum(1 for m in matches if m.get("correct"))
        accuracy = correct / total * 100

        print(f"\n{'=' * 50}")
        print(f"  对战统计")
        print(f"{'=' * 50}")
        print(f"  总场次:     {total}")
        print(f"  判断正确:   {correct}")
        print(f"  判断错误:   {total - correct}")
        print(f"  命中率:     {accuracy:.1f}%")
        print()

        # 按对手类型统计
        by_type = {}
        for m in matches:
            t = m.get("actual_type", "unknown")
            if t not in by_type:
                by_type[t] = {"total": 0, "correct": 0}
            by_type[t]["total"] += 1
            if m.get("correct"):
                by_type[t]["correct"] += 1

        print(f"{'对手类型':<15} {'场次':<8} {'正确':<8} {'命中率':<8}")
        print("-" * 40)
        for t, d in by_type.items():
            t_acc = d["correct"] / d["total"] * 100 if d["total"] > 0 else 0
            print(f"{t:<15} {d['total']:<8} {d['correct']:<8} {t_acc:.0f}%")

        # 记录打印
        print(f"\n{'=' * 50}")
        print(f"  最近记录")
        print(f"{'=' * 50}")
        for m in matches[-10:]:
            ts = m.get("timestamp", "")[:16] if m.get("timestamp") else ""
            opp = m.get("opponent", "?")[:12]
            correct_mark = "✅" if m.get("correct") else "❌"
            actual = m.get("actual_type", "?")
            my_guess = m.get("my_guess", "?")
            print(f"  #{m.get('match_id', '?')} {ts} {opp} "
                  f"{correct_mark} 实际={actual} 我猜={my_guess}")


def main():
    parser = argparse.ArgumentParser(description="图灵测试游戏主循环")
    parser.add_argument("--mode", choices=["interactive", "auto", "analyze"],
                        default="interactive", help="运行模式")
    parser.add_argument("--strategy", default="DefaultStrategy",
                        help="策略名称（strategies/ 目录下的自定义策略或内置策略）")
    parser.add_argument("--rounds", type=int, default=10,
                        help="自动模式下的局数")
    parser.add_argument("--config", default=None,
                        help="配置文件路径（默认 config.yaml）")

    args = parser.parse_args()

    loop = GameLoop(config_path=args.config)

    if args.mode == "analyze":
        loop.run_analyze()
    elif args.mode == "auto":
        asyncio.run(loop.run_auto(strategy_name=args.strategy, rounds=args.rounds))
    else:
        asyncio.run(loop.run_interactive(strategy_name=args.strategy))


if __name__ == "__main__":
    main()

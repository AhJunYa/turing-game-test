"""
strategy_loader.py — 策略插件加载器
自动扫描 strategies/ 目录，发现并加载所有自定义策略
"""
import os, sys, importlib, inspect
from typing import Dict

# 确保项目根目录在 sys.path 中
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from engine.strategy_base import StrategyBase


def discover_strategies() -> Dict[str, StrategyBase]:
    """
    扫描 strategies/ 目录，加载所有策略类

    返回:
        {"策略类名": StrategyBase实例, ...}
    """
    strategies = {}
    strategy_dir = os.path.join(PROJECT_ROOT, "strategies")

    if not os.path.exists(strategy_dir):
        print("[Loader] strategies/ 目录不存在")
        return strategies

    for f in sorted(os.listdir(strategy_dir)):
        if not f.endswith("_strategy.py") or f.startswith("_"):
            continue

        module_name = f[:-3]
        try:
            module = importlib.import_module(f"strategies.{module_name}")
        except Exception as e:
            print(f"[Loader] 跳过 {f}: 导入失败 — {e}")
            continue

        for name, cls in inspect.getmembers(module, inspect.isclass):
            if (name.endswith("Strategy")
                    and name != "StrategyBase"
                    and issubclass(cls, StrategyBase)
                    and cls is not StrategyBase):

                try:
                    instance = cls()
                    strategies[name] = instance
                    print(f"[Loader] 已加载策略: {name} — {instance.description}")
                except Exception as e:
                    print(f"[Loader] 实例化 {name} 失败: {e}")

    if not strategies:
        print("[Loader] 未发现自定义策略")

    return strategies


def list_strategies() -> list:
    """列出所有可用策略的信息"""
    strategies = discover_strategies()
    result = []
    for name, instance in strategies.items():
        result.append({
            "name": name,
            "description": instance.description,
            "traps_count": len(instance.traps),
        })
    return result


if __name__ == "__main__":
    print("发现的策略:")
    for s in list_strategies():
        print(f"  {s['name']}: {s['description']} ({s['traps_count']} 个陷阱)")

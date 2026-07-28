"""
strategy_base.py — 策略基类
所有自定义策略继承此类，只需重写 decide() 方法

子类可覆盖的方法:
- decide(conversation, game_state) -> dict    # 核心决策
- on_match_start()                             # 新局回调
- on_match_end(result)                         # 结束回调
- on_message(msg)                              # 新消息回调
- on_error(error)                              # 错误回调
"""
import json, os, re
from typing import List, Dict, Optional

# 配置/策略文件路径（相对于项目根目录）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TRAP_FILE = os.path.join(PROJECT_ROOT, "strategies", "trap_questions.json")
DEFAULT_JUDGMENT_FILE = os.path.join(PROJECT_ROOT, "strategies", "judgment_rules.json")
DEFAULT_REPLY_FILE = os.path.join(PROJECT_ROOT, "strategies", "reply_templates.json")
DEFAULT_LOG_FILE = os.path.join(PROJECT_ROOT, "records", "match_log.jsonl")


class StrategyBase:
    """所有策略的基类"""

    def __init__(self):
        self.name = "BaseStrategy"
        self.description = "基础策略：使用 JSON 配置的陷阱题和规则"

        self.traps: List[dict] = self._load_json(DEFAULT_TRAP_FILE, "traps", [])
        self.judgment: dict = self._load_json(DEFAULT_JUDGMENT_FILE, default={})
        self.replies: dict = self._load_json(DEFAULT_REPLY_FILE, default={})
        self.log_file: str = DEFAULT_LOG_FILE

        self.current_match = {
            "match_id": 0,
            "opponent": "",
            "conversation": [],
            "my_guess": None,
            "start_time": None,
        }

    # ========================================================
    # 子类必须重写的方法
    # ========================================================

    def decide(self, conversation: List[Dict], game_state: Dict) -> Dict:
        """
        核心决策方法

        参数:
            conversation: 对话历史
                [{"role": "opponent"/"me"/"system", "text": "...", "time": "..."}]
            game_state: 当前游戏状态
                {"time_left": int(秒), "guess_unlocked": bool, "they_locked": bool,
                 "i_locked": bool, "round_complete": bool, "guess_buttons_available": bool,
                 "in_match": bool}

        返回值:
            {"action": "reply"/"guess"/"wait", "text": "回复内容", "guess": "human"/"ai"/None}
            - action="reply": 发送 text 给对手
            - action="guess": 提交判断（guess 字段）
            - action="wait": 继续等待
        """
        raise NotImplementedError("子类必须实现 decide() 方法")

    # ========================================================
    # 可选重写的回调
    # ========================================================

    def on_match_start(self):
        """新对局开始时的回调"""
        self.current_match["match_id"] += 1
        self.current_match["conversation"] = []
        self.current_match["my_guess"] = None
        self.current_match["start_time"] = None

    def on_match_end(self, result: dict):
        """对局结束时的回调，result 包含结算信息"""
        self._log_match(result)

    def on_message(self, msg: dict):
        """收到新消息时的回调"""
        self.current_match["conversation"].append(msg)

    def on_error(self, error: Exception):
        """出错时的回调"""
        print(f"[{self.name}] 错误: {error}")

    # ========================================================
    # 内置工具方法
    # ========================================================

    def get_last_opponent_message(self, conversation: List[Dict] = None) -> str:
        """获取对方最新一条消息的文本"""
        conv = conversation or self.current_match.get("conversation", [])
        for msg in reversed(conv):
            if msg.get("role") == "opponent":
                return msg.get("text", "")
        return ""

    def get_all_opponent_messages(self, conversation: List[Dict] = None) -> List[str]:
        """获取对方所有消息文本"""
        conv = conversation or self.current_match.get("conversation", [])
        return [msg["text"] for msg in conv if msg.get("role") == "opponent"]

    def score_conversation(self, conversation: List[Dict] = None) -> int:
        """
        根据 judgment_rules.json 对对话打分
        正数=偏真人，负数=偏AI
        """
        conv = conversation or self.current_match.get("conversation", [])
        score = 0
        rules = self.judgment.get("rules", [])
        trigger_counts = {}

        for msg in conv:
            text = msg.get("text", "")
            if msg.get("role") != "opponent":
                continue

            for rule in rules:
                rid = rule.get("id", "")
                max_trigger = rule.get("max_trigger", 999)
                if trigger_counts.get(rid, 0) >= max_trigger:
                    continue

                for pattern in rule.get("patterns", []):
                    if re.search(pattern, text, re.IGNORECASE):
                        score += rule.get("score", 0)
                        trigger_counts[rid] = trigger_counts.get(rid, 0) + 1
                        break

        return score

    def check_traps(self, text: str) -> List[dict]:
        """
        检查对方消息是否落入陷阱
        返回匹配到的陷阱列表
        """
        hits = []
        for trap in self.traps:
            for pattern in trap.get("responses", {}).get("ai_patterns", []):
                if re.search(pattern.get("pattern", ""), text, re.IGNORECASE):
                    hits.append({
                        "trap_id": trap["id"],
                        "trap_question": trap["question"],
                        "matched_pattern": pattern,
                        "type": "ai_pattern",
                    })
                    break
        return hits

    def get_reply(self, category: str, key: str, default: str = "") -> str:
        """从回复模板中取一条回复"""
        import random
        replies = self.replies.get(category, {}).get(key, [])
        if replies:
            return random.choice(replies)
        return default

    def get_guess_from_score(self, score: int) -> str:
        """
        根据分数返回猜测
        阈值从 judgment_rules.json 的 thresholds 读取
        """
        thresholds = self.judgment.get("thresholds", {})
        if score >= thresholds.get("definitely_human", 5):
            return "human"
        elif score >= thresholds.get("probably_human", 2):
            return "human"
        elif score <= thresholds.get("definitely_ai", -5):
            return "ai"
        elif score <= thresholds.get("probably_ai", -3):
            return "ai"
        return None  # 不确定

    # ========================================================
    # 内部方法
    # ========================================================

    def _load_json(self, path: str, key: str = None, default=None):
        """从 JSON 文件加载配置"""
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if key:
                return data.get(key, default)
            return data
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"[Config] 无法加载 {path}: {e}")
            return default if default is not None else {}

    def _log_match(self, result: dict):
        """记录对局结果到 JSONL 文件"""
        record = {
            **result,
            "match_id": self.current_match["match_id"],
            "opponent": self.current_match.get("opponent", ""),
            "strategy": self.name,
            "num_messages": len(self.current_match.get("conversation", [])),
        }

        os.makedirs(os.path.dirname(self.log_file), exist_ok=True)
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

        print(f"[{self.name}] 本局记录: {record.get('correct')} | "
              f"对手={record.get('actual_type')} | "
              f"我猜={record.get('my_guess')}")


class DefaultStrategy(StrategyBase):
    """
    默认策略 — 作为开箱即用的示范
    使用 trap_questions.json + judgment_rules.json 自动判定
    """

    def __init__(self):
        super().__init__()
        self.name = "DefaultStrategy"
        self.description = "默认策略：陷阱题探测 + 关键词打分 + 阈值判定"

        # 开场阶段标记
        self._greeted = False
        self._traps_sent = []
        self._trap_results = []

    def decide(self, conversation, game_state):
        # 未在游戏中
        if not game_state.get("in_match"):
            return {"action": "wait"}

        # 局已结束
        if game_state.get("round_complete"):
            return {"action": "wait"}

        opponent_msgs = self.get_all_opponent_messages(conversation)

        # 1. 如果还没说过话，发开场白
        if not self._greeted:
            self._greeted = True
            reply = self.get_reply("openings", "default", "你好啊")
            return {"action": "reply", "text": reply}

        # 2. 如果已经锁定或对方锁了，做判断
        if game_state.get("guess_buttons_available") and (
            game_state.get("they_locked") or len(conversation) >= 6
        ):
            score = self.score_conversation(conversation)
            guess = self.get_guess_from_score(score)
            if guess:
                return {"action": "guess", "guess": guess}

            # 未达到阈值，用最后消息特征
            last = opponent_msgs[-1] if opponent_msgs else ""
            if len(last) < 5 or "嗯" in last or "好的" in last:
                return {"action": "guess", "guess": "ai"}
            return {"action": "guess", "guess": "human"}

        # 3. 有对方消息，检查陷阱并回应
        if opponent_msgs:
            last_msg = opponent_msgs[-1]

            # 检查陷阱命中
            trap_hits = self.check_traps(last_msg)
            if trap_hits:
                self._trap_results.append({"msg": last_msg, "hits": trap_hits})

            # 选择性发新陷阱
            for trap in self.traps:
                trap_id = trap["id"]
                if trap_id not in self._traps_sent and len(conversation) >= 3:
                    self._traps_sent.append(trap_id)
                    return {"action": "reply", "text": trap["question"]}

            # 默认回复
            if len(self._traps_sent) >= 2:
                return {"action": "reply", "text": self.get_reply("responses", "generic", "哦", ["哦", "这样啊", "嗯嗯"])}

        return {"action": "reply", "text": self.get_reply("responses", "generic", "然后呢", ["然后呢", "说说看"])}


# ========================================================
# 快速手动测试
# ========================================================
if __name__ == "__main__":
    strategy = DefaultStrategy()
    print(f"策略: {strategy.name} - {strategy.description}")
    print(f"已加载 {len(strategy.traps)} 个陷阱题")
    print(f"已加载 {len(strategy.judgment.get('rules', []))} 条判断规则")

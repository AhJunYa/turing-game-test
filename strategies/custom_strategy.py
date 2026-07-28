"""
custom_strategy.py — 自定义策略示例
继承 StrategyBase 重写 decide() 即可，不用动引擎

实现你的策略步骤:
1. 复制这个文件重命名为 my_awesome_strategy.py
2. 把类名 MyStrategy 改成你想要的（必须以 Strategy 结尾）
3. 重写 decide() 方法
4. 运行: python engine/game_loop.py --mode auto --strategy 你的类名
"""
import random
from engine.strategy_base import StrategyBase


class MyStrategy(StrategyBase):
    """我的自定义策略 — 改这个文件实现你自己的逻辑"""

    def __init__(self):
        super().__init__()
        self.name = "MyStrategy"
        self.description = "自定义策略示例：混合陷阱探测 + 语气分析 + 时间压力判断"

        # 你的自定义状态
        self._phase = "greeting"  # greeting / probing / trapping / deciding
        self._my_persona = "sarcastic"  # friendly / sarcastic / direct / random

    def decide(self, conversation, game_state):
        """
        核心决策方法

        参数:
            conversation: 对话历史
                [{"role": "opponent"/"me"/"system", "text": "...", "time": "..."}]
            game_state: 游戏状态
                {time_left, guess_unlocked, they_locked, round_complete, ...}

        返回值:
            {"action": "reply"/"guess"/"wait",
             "text": "回复内容",
             "guess": "human"/"ai"/None}
        """
        # === 1. 检查游戏状态 ===
        if not game_state.get("in_match"):
            return {"action": "wait"}

        if game_state.get("round_complete"):
            return {"action": "wait"}

        # === 2. 检查是否需要锁定 ===
        # 对方已经锁了，必须在45秒内判断
        if game_state.get("guess_buttons_available") and game_state.get("they_locked"):
            score = self._analyze(conversation)
            guess = self._decide_guess(score, conversation, game_state)
            return {"action": "guess", "guess": guess}

        # === 3. 获取对方最新消息 ===
        last_msg = self.get_last_opponent_message(conversation)

        if not last_msg:
            # 还没说过话，选个开场白
            reply = self._pick_greeting()
            self._phase = "probing"
            return {"action": "reply", "text": reply}

        # === 4. 根据阶段决策 ===
        opponent_msgs = self.get_all_opponent_messages(conversation)

        # 如果对话够多了，做判断
        if len(opponent_msgs) >= 3 and game_state.get("guess_buttons_available"):
            score = self._analyze(conversation)
            guess = self._decide_guess(score, conversation, game_state)
            if guess:
                return {"action": "guess", "guess": guess}

        # 时间快到了还没锁，主动锁
        if game_state.get("time_left", 999) < 30 and game_state.get("guess_buttons_available"):
            score = self._analyze(conversation)
            guess = self._decide_guess(score, conversation, game_state)
            return {"action": "guess", "guess": guess or "human"}

        # === 5. 发陷阱题或继续闲聊 ===
        for trap in self.traps:
            if self._phase == "probing" and trap.get("timing") in ["opening", "second_message"]:
                self._phase = "trapping"
                return {"action": "reply", "text": trap["question"]}

        # 默认回复
        reply = self._generate_reply(last_msg)
        return {"action": "reply", "text": reply}

    def _analyze(self, conversation):
        """
        分析对话，给对手打分
        可在此扩展你的分析逻辑
        """
        score = 0
        opponent_msgs = self.get_all_opponent_messages(conversation)

        for msg in opponent_msgs:
            # 1. 消息长度分析
            if len(msg) > 30:
                score += 1  # 长消息偏真人
            elif len(msg) < 5:
                score -= 1  # 短敷衍偏AI

            # 2. 语气分析
            if "?" in msg or "？" in msg:
                score += 1  # 反问偏真人
            if "!" in msg or "！" in msg:
                score += 1  # 有情绪偏真人

            # 3. 标点符号使用
            if "。" in msg or "，" in msg or "、" in msg:
                score += 1  # 正常标点偏真人
            if msg.isdigit():
                score -= 1  # 纯数字很怪

            # 4. 检查陷阱命中
            for hit in self.check_traps(msg):
                for p in hit.get("matched_pattern", {}):
                    weight = p.get("weight", 0)
                    score -= weight

        # 使用基类的打分系统（从 JSON 配置读取）
        json_score = self.score_conversation(conversation)
        score += json_score

        return score

    def _decide_guess(self, score, conversation, game_state):
        """根据分数决定猜测，可自定义额外条件"""
        # 纯数字开场直接猜AI（结合实际情况）
        first_msg = self.get_all_opponent_messages(conversation)
        if first_msg and first_msg[0].isdigit() and len(first_msg[0]) <= 6:
            return "human"  # 2026-07-28 测试发现发数字的反而大概率是真人

        # 按分数判断
        if score >= 3:
            return "human"
        elif score <= -3:
            return "ai"
        elif game_state.get("time_left", 999) < 20:
            # 时间压力下，保守猜
            return "human" if score >= 0 else "ai"

        return None  # 不确定，继续聊

    def _pick_greeting(self):
        """选择一个开场白"""
        greetings = [
            "你好啊",
            "在干嘛呢",
            "你觉得我是人还是AI",
            "你好 你打游戏吗",
            "好无聊 聊会天",
        ]
        if self._my_persona == "sarcastic":
            greetings = ["开始你的表演", "让我猜猜你是AI还是人", "来了老弟"]
        elif self._my_persona == "friendly":
            greetings = ["你好呀", "嗨 今天怎么样", "吃饭了吗"]

        return random.choice(greetings)

    def _generate_reply(self, last_msg):
        """根据对方最后一条消息生成回复"""
        # 如果对方问问题，反问回去
        if "?" in last_msg or "？" in last_msg:
            return "你呢"

        # 如果对方很短，抛陷阱
        if len(last_msg) < 4:
            for trap in self.traps[:2]:
                return trap["question"]

        # 默认回复
        return "哦 这样啊 然后呢"

    def on_match_start(self):
        """新对局开始"""
        super().on_match_start()
        self._phase = "greeting"
        print(f"[{self.name}] 新对局开始，当前人格: {self._my_persona}")

    def on_match_end(self, result):
        """对局结束"""
        super().on_match_end(result)

    def on_error(self, error):
        print(f"[{self.name}] 出错了: {error}")

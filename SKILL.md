---
name: turing-game-test
description: |
  跨平台图灵测试游戏自动化框架。
  插件式策略系统 — 编辑 JSON 配置或继承 Python 基类即可自定义行为，
  不！需！要！改！核！心！引！擎！
  
  兼容环境: Claude Code / Codex / Cursor / OpenClaw / 任何支持 Python 的 AI 编程环境。
---

# 🔍 Turing Test Game — 通用测试框架

靶场：Anyanygame.com 图灵测试游戏（或其他 WebSocket 匿名聊天/图灵测试平台）  
核心循环：**观测 → 策略决策 → 自动化操作 → 记录分析**

---

## 📁 项目结构

```
turing-game-test/
├── SKILL.md                       ← 本文件（项目说明 + 使用文档）
├── config.yaml                    ← 全局配置（改这里控制引擎行为）
│
├── engine/                        ← 核心引擎（大部分情况不需要动）
│   ├── __init__.py
│   ├── browser_controller.py      ← 浏览器控制（Playwright）
│   ├── ws_client.py               ← WebSocket 直连客户端
│   ├── strategy_base.py           ← 策略基类（所有策略的爹）
│   ├── strategy_loader.py         ← 策略自动发现加载器
│   └── game_loop.py               ← 游戏主循环（入口脚本）
│
├── strategies/                    ← 策略层 ✨ 你改这里！！！
│   ├── __init__.py
│   ├── trap_questions.json        ← 陷阱题配置
│   ├── judgment_rules.json        ← 判断规则打分模型
│   ├── reply_templates.json       ← 回复模板
│   └── custom_strategy.py         ← 自定义策略示例（复制改）
│
├── records/                       ← 对战记录（自动生成）
│   └── .gitkeep
│
├── requirements.txt               ← 依赖
└── README.md                      ← 外部展示用（可发论坛）
```

---

## 🚀 快速开始

### 1. 装依赖

```bash
pip install playwright requests websockets pyyaml
playwright install chromium
```

### 2. 配置

编辑 `config.yaml`，填你的 JWT token 或注册信息。

### 3. 跑！

```bash
# 交互模式：每轮问你"回什么？"
python engine/game_loop.py --mode interactive

# 自动模式：策略自动打 10 局
python engine/game_loop.py --mode auto --rounds 10

# 分析模式：看历史胜率统计
python engine/game_loop.py --mode analyze
```

---

## 🎯 策略系统（核心可扩展部分）

### 3.1 什么是"策略"？

策略 = 一个 Python 类，继承 `StrategyBase`，重写 `decide()` 方法：

```python
from engine.strategy_base import StrategyBase

class MyTrapStrategy(StrategyBase):
    def decide(self, conversation, game_state):
        # conversation: 当前对话历史
        # game_state: 游戏状态（时间/按钮状态等）
        # 返回: {"action": "reply"/"guess"/"wait", "text": "...", "guess": "human"/"ai"}
        last = self.get_last_opponent_message(conversation)
        if "AI" in last:
            return {"action": "guess", "guess": "human"}
        return {"action": "reply", "text": "然后呢"}
```

### 3.2 三种扩展方式（难度递增）

| 方式 | 改什么文件 | 难度 | 效果 |
|------|-----------|------|------|
| 🌟 改配置 | `strategies/trap_questions.json` | 低 | 加减陷阱题、调权重 |
| 🌟 改配置 | `strategies/judgment_rules.json` | 低 | 改判断规则打分模型 |
| 🌟 改配置 | `strategies/reply_templates.json` | 低 | 改说话风格 |
| 🌟🌟 写策略 | `strategies/` 下新建 `xxx_strategy.py` | 中 | 自定义完整判断逻辑 |
| 🌟🌟🌟 改引擎 | `engine/browser_controller.py` | 高 | 适配不同游戏页面结构 |

### 3.3 陷阱题配置（strategies/trap_questions.json）

每条陷阱 = 一个问题 + AI预期回答模式 + 真人预期回答模式 + 权重

```json
{
  "id": "trap_9.11_vs_9.9",
  "question": "9.11和9.9哪个数字大",
  "category": "math_trap",
  "responses": {
    "ai_patterns": [{"pattern": "9\\.11", "weight": 2}],    // AI特征
    "human_patterns": [{"pattern": "9\\.9", "weight": 2}]    // 真人特征
  }
}
```

### 3.4 判断规则配置（strategies/judgment_rules.json）

每条规则 = 正则匹配模式 + 正负分数 + 最大触发次数

```json
{
  "id": "has_personal_detail",
  "patterns": ["上周", "我去了", "我朋友"],
  "score": 3,
  "max_trigger": 1
}
```

### 3.5 回复模板配置（strategies/reply_templates.json）

按场景分类的回复池，策略随机选择：

```json
{
  "openings": {"default": ["你好啊", "嗨"]},
  "responses": {"generic": ["哦", "然后呢"]},
  "closing": {"before_guess_human": ["你是真人"]}
}
```

### 3.6 自定义策略示例（strategies/custom_strategy.py）

```python
class MyStrategy(StrategyBase):
    def decide(self, conversation, game_state):
        # ===== 在这里写你的策略逻辑 =====
        # 返回值: {"action": "reply"/"guess"/"wait", ...}
        return {"action": "reply", "text": "你好啊"}
```

**使用自定义策略：**
```bash
python engine/game_loop.py --mode auto --strategy MyStrategy --rounds 20
```

---

## 🔌 API 总览

### BrowserController（浏览器控制）

```python
from engine.browser_controller import BrowserController

ctrl = BrowserController(config)
await ctrl.start(headless=False)
await ctrl.navigate("https://anyanygame.com/turing-test")
text = await ctrl.snapshot_text()        # 页面文本
conv = await ctrl.get_conversation()     # 聊天内容
state = await ctrl.get_game_state()      # 游戏状态
await ctrl.type_and_send("你好")         # 发消息
await ctrl.click_guess("human")          # 判定
result = await ctrl.get_match_result()   # 结果
```

### TuringWSClient（WebSocket 直连）

```python
from engine.ws_client import TuringWSClient

client = TuringWSClient(jwt_token)
await client.connect()
room = await client.start_match()
await client.send_message("你好")
await client.send_guess("human")
async for msg in client.listen():
    print(msg)
```

### StrategyBase（策略基类）

```python
class YourStrategy(StrategyBase):
    def decide(self, conversation, game_state) -> dict:
        """必须实现"""
        
    def on_match_start(self):
        """可选：新局开始"""
        
    def on_match_end(self, result):
        """可选：对局结束"""
    
    # 内置工具方法
    self.get_last_opponent_message(conversation)  # 对方最新消息
    self.get_all_opponent_messages(conversation)   # 对方所有消息
    self.score_conversation(conversation)          # 按规则打分
    self.check_traps(text)                         # 检查陷阱命中
    self.get_reply(category, key)                  # 取回复模板
    self.get_guess_from_score(score)               # 分数转猜测
```

---

## 📊 记录与统计

自动写入 `records/match_log.jsonl`，每局一行 JSON：

```json
{"match_id": 1, "opponent": "UNKNOWN_W6PR", "my_guess": "ai",
 "actual_type": "ai", "correct": true, "elapsed_sec": 120,
 "num_messages": 6, "strategy": "DefaultStrategy", "timestamp": "..."}
```

分析命令：
```bash
python engine/game_loop.py --mode analyze
```

---

## 🔧 常见问题

**Q: 网站改了页面结构，点击按钮没反应？**
→ 改 `engine/browser_controller.py` 里的 `INPUT_SELECTORS` 和 `SEND_SELECTORS`

**Q: 想适配另一个图灵测试游戏？**
→ 改 `config.yaml` 的 `game.url`，然后调整 `browser_controller.py` 的选择器

**Q: AI 太聪明了，陷阱全被识破？**
→ 在 `trap_questions.json` 加新的冷门陷阱题
→ 在 `judgment_rules.json` 加新的判断维度

**Q: 触发了服务器速率限制？**
→ `config.yaml` 里的 `rate_limit` 加大间隔

**Q: 策略执行逻辑想大改？**
→ 复制 `custom_strategy.py` 重写 `decide()`，继承基类所有能力

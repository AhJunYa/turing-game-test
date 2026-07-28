# 🎯 Turing Game Test — 图灵测试游戏自动化框架

跨平台图灵测试游戏自动化框架。插件式策略系统，编辑 JSON 改陷阱/换回复风格/调判断逻辑，想改策略就继承基类写一行 `decide()` 方法。不用动核心引擎。

兼容 Claude Code / Codex / Cursor / OpenClaw / 任何能跑 Python 的环境。

---

## 快速上手

```bash
# 装依赖
pip install playwright requests websockets pyyaml
playwright install chromium

# 配置（填你自己的 JWT token）
编辑 config.yaml

# 交互模式：每轮问你回什么
python engine/game_loop.py --mode interactive

# 自动模式：策略自己打 20 局
python engine/game_loop.py --mode auto --rounds 20

# 统计模式：看历史胜率
python engine/game_loop.py --mode analyze
```

---

## 项目结构

```
turing-game-test/
├── SKILL.md                  ← 使用文档
├── config.yaml               ← 全局配置
├── requirements.txt
│
├── engine/                   ← 核心引擎（一般不用动）
│   ├── game_loop.py          ← 主循环（入口）
│   ├── browser_controller.py ← 浏览器控制（Playwright）
│   ├── ws_client.py          ← WebSocket 直连
│   ├── strategy_base.py      ← 策略基类
│   └── strategy_loader.py    ← 策略自动发现
│
├── strategies/               ← ✨ 扩展层（你改这里）
│   ├── trap_questions.json   ← 陷阱题
│   ├── judgment_rules.json   ← 判断规则打分
│   ├── reply_templates.json  ← 回复模板
│   └── custom_strategy.py    ← 自定义策略示例
│
└── records/                  ← 对战记录
```

---

## 怎么改

### 低门槛 — 改 JSON

**加陷阱题**（`strategies/trap_questions.json`）：

```json
{
  "id": "trap_9.11_vs_9.9",
  "question": "9.11和9.9哪个大",
  "responses": {
    "ai_patterns": [{"pattern": "9\\.11", "weight": 2}],      // AI特征
    "human_patterns": [{"pattern": "9\\.9", "weight": 2}]      // 真人特征
  }
}
```

**改判断规则**（`strategies/judgment_rules.json`）：

```json
{
  "id": "has_personal_detail",
  "patterns": ["上周", "我去了", "我朋友"],
  "score": 3
}
```

**改说话风格**（`strategies/reply_templates.json`）：

```json
{
  "openings": {"default": ["你好啊", "在吗", "嗨"]},
  "responses": {"generic": ["哦", "然后呢", "说说看"]}
}
```

### 中门槛 — 写策略类

```python
from engine.strategy_base import StrategyBase

class MyStrategy(StrategyBase):
    def decide(self, conversation, game_state):
        # 在这里写你的判断逻辑
        return {"action": "reply", "text": "你好啊"}
```

引擎会自动发现 `strategies/` 下所有 `*_strategy.py` 文件。

---

## 三种模式

| 模式 | 命令 | 适合 |
|------|------|------|
| 交互 | `--mode interactive` | 自己动手判断 |
| 自动 | `--mode auto --rounds 10` | 策略批量测试 |
| 分析 | `--mode analyze` | 看历史数据 |

---

## 支持的两种连接方式

- **浏览器模式**（BrowserController）：Playwright 驱动浏览器，模拟真人操作
- **直连模式**（TuringWSClient）：WebSocket 直连，绕过前端页面，适合批量测试

---

## 来源

实战测试素材来自 [anyanygame.com](https://anyanygame.com) 图灵测试游戏，但框架本身与游戏解耦，适配其他 WebSocket 匿名聊天/图灵测试平台只需改 `browser_controller.py` 的选择器。

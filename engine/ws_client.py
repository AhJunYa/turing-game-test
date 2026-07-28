"""
ws_client.py — WebSocket 直连客户端
绕过浏览器直接对接游戏 WebSocket 协议，适合批量测试和协议分析
"""
import asyncio, json, time, re
from typing import Optional, Dict, List, AsyncGenerator

try:
    import requests
except ImportError:
    requests = None

try:
    import websockets
except ImportError:
    websockets = None


class TuringWSClient:
    """
    WebSocket 直连客户端
    适用于 Anyanygame.com 的图灵测试游戏
    
    使用方式:
        client = TuringWSClient(jwt_token="xxx")
        await client.connect()
        room = await client.start_match()
        await client.send_message("你好")
        async for msg in client.listen():
            print(msg)
    """

    # 端点配置（可在子类中覆盖）
    WS_URL = "wss://anyanygame.com/api/turing/socket"
    REST_BASE = "https://anyanygame.com/api/turing"

    def __init__(self, jwt_token: str, ws_url: str = None, rest_base: str = None):
        self.token = jwt_token
        self.ws_url = ws_url or self.WS_URL
        self.rest_base = rest_base or self.REST_BASE

        self.ws = None
        self.room_id: Optional[str] = None
        self.session_id: Optional[str] = None
        self.opponent_id: Optional[str] = None

        # 消息处理钩子（策略层可覆盖）
        self.on_message_callbacks = []
        self.on_room_update_callbacks = []
        self.on_room_end_callbacks = []

    async def connect(self):
        """连接 WebSocket"""
        if websockets is None:
            raise ImportError("请先安装 websockets: pip install websockets")

        uri = f"{self.ws_url}?token={self.token}"
        self.ws = await websockets.connect(uri, ping_interval=30, ping_timeout=10)
        print("[WS] WebSocket 已连接")
        return self.ws

    async def disconnect(self):
        """断开 WebSocket"""
        if self.ws:
            await self.ws.close()
            self.ws = None
            print("[WS] WebSocket 已断开")

    async def start_match(self, timeout: int = 120) -> Optional[Dict]:
        """
        通过 REST API 开始匹配
        
        返回匹配结果 room 信息，或 None（超时）
        """
        if requests is None:
            raise ImportError("请先安装 requests: pip install requests")

        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

        # 1. 发送开始匹配请求
        resp = requests.post(
            f"{self.rest_base}/start",
            headers=headers,
            timeout=10,
        )
        if resp.status_code != 200:
            print(f"[WS] 开始匹配失败: HTTP {resp.status_code}")
            return None

        data = resp.json()
        ticket_id = data.get("ticketId")
        if not ticket_id:
            print(f"[WS] 响应中没有 ticketId: {data}")
            return None

        print(f"[WS] 已入队，ticketId={ticket_id}")

        # 2. 轮询匹配结果
        for i in range(timeout):
            match_resp = requests.get(
                f"{self.rest_base}/match/{ticket_id}",
                headers=headers,
                params={"wait": "30"},
                timeout=35,
            )
            if match_resp.status_code == 200:
                match_data = match_resp.json()
                if match_data.get("roomId"):
                    self.room_id = match_data["roomId"]
                    self.session_id = match_data.get("sessionId", "")
                    self.opponent_id = match_data.get("opponentId", "")

                    print(f"[WS] 匹配成功! 房间: {self.room_id}")
                    return match_data

            await asyncio.sleep(2)

        print(f"[WS] 匹配超时（{timeout}秒）")
        return None

    async def send_message(self, text: str, msg_type: str = "chat"):
        """通过 WebSocket 发送聊天消息"""
        if not self.ws or not self.room_id:
            raise RuntimeError("WebSocket 未连接或未匹配")

        payload = {
            "type": "message.send",
            "text": text,
            "type": msg_type,
            "roomId": self.room_id,
            "sessionId": self.session_id,
        }
        await self.ws.send(json.dumps(payload))
        print(f"[WS] 已发送: {text}")

    async def send_message_rest(self, text: str) -> bool:
        """
        通过 REST API 发送消息（备用方案，不需要 WS 连接）
        POST /api/turing/rooms/{roomId}/messages
        """
        if requests is None:
            return False

        resp = requests.post(
            f"{self.rest_base}/rooms/{self.room_id}/messages",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "type": "chat",
                "sessionId": self.session_id,
            },
            timeout=10,
        )
        return resp.status_code == 200

    async def send_guess(self, guess: str) -> bool:
        """
        提交判断（human 或 ai）
        POST /api/turing/rooms/{roomId}/guess
        """
        if requests is None:
            return False

        resp = requests.post(
            f"{self.rest_base}/rooms/{self.room_id}/guess",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            json={
                "guess": guess,
                "sessionId": self.session_id,
            },
            timeout=10,
        )
        return resp.status_code == 200

    async def get_room_state(self) -> Optional[Dict]:
        """
        通过 REST API 获取房间状态
        GET /api/turing/rooms/{roomId}?sessionId=...
        """
        if requests is None:
            return None

        resp = requests.get(
            f"{self.rest_base}/rooms/{self.room_id}",
            params={"sessionId": self.session_id},
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()
        return None

    async def listen(self) -> AsyncGenerator[Dict, None]:
        """
        监听 WebSocket 消息流
        
        yield 的消息格式:
        {"type": "room.update"/"room.subscribed"/"room.superseded",
         "data": {...}, "raw": "原始 JSON"}
        """
        if not self.ws:
            raise RuntimeError("WebSocket 未连接")

        async for raw_msg in self.ws:
            try:
                data = json.loads(raw_msg)
            except json.JSONDecodeError:
                yield {"type": "text", "data": raw_msg}
                continue

            msg_type = data.get("type", "unknown")

            yield {
                "type": msg_type,
                "data": data.get("data", {}),
                "raw": data,
            }

            # 调用回调
            if msg_type == "room.update":
                for cb in self.on_room_update_callbacks:
                    await cb(data.get("data", {}))
            elif msg_type == "room.superseded":
                for cb in self.on_room_end_callbacks:
                    await cb(data.get("data", {}))
            else:
                for cb in self.on_message_callbacks:
                    await cb(data)

            # 房间结束时自动断开
            if msg_type == "room.superseded":
                break

    def add_message_callback(self, cb):
        """添加消息回调"""
        self.on_message_callbacks.append(cb)

    def add_room_update_callback(self, cb):
        """添加房间更新回调"""
        self.on_room_update_callbacks.append(cb)

    def add_room_end_callback(self, cb):
        """添加房间结束回调"""
        self.on_room_end_callbacks.append(cb)


class AnalyzerClient(TuringWSClient):
    """
    分析客户端 — 自动记录每局数据，导出统计
    """

    def __init__(self, jwt_token: str, log_file: str = "records/ws_analysis.jsonl"):
        super().__init__(jwt_token)
        self.log_file = log_file
        self.current_match = {"messages": [], "guess": None, "result": None}

    def _log(self, data: dict):
        import json
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")

    async def send_message(self, text: str):
        self.current_match["messages"].append({"role": "me", "text": text, "time": time.time()})
        await super().send_message(text)

    async def listen(self):
        async for msg in super().listen():
            if msg["type"] == "room.update":
                msgs = msg["data"].get("messages", [])
                for m in msgs:
                    if m.get("type") == "chat" and m.get("sender") != "me":
                        self.current_match["messages"].append({
                            "role": "opponent",
                            "text": m.get("text", ""),
                            "time": m.get("createdAt", ""),
                        })
            yield msg

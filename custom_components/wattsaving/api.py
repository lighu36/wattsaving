"""能效充 REST API 客户端。

协议来自 com.zzcyi.wattsavingclient v1.0.44 逆向：
请求体 {origin, data, seq, timeStamp, sig}
- data = Base64(AES-CBC-PKCS5(业务JSON))，key=iv="2018201820182018"
- sig  = HmacMD5(origin + data + seq + timeStamp)，小写 hex
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import AES_IV, AES_KEY, BASE_URL, ORIGIN

_LOGGER = logging.getLogger(__name__)


class NxcError(Exception):
    """API 异常。"""


class NxcAuthError(NxcError):
    """认证失败。"""


def _aes_encrypt(text: str) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text.encode("utf-8")) + padder.finalize()
    cipher = Cipher(algorithms.AES(AES_KEY), modes.CBC(AES_IV))
    enc = cipher.encryptor()
    return base64.b64encode(enc.update(data) + enc.finalize()).decode()


def _aes_decrypt(b64: str) -> str:
    raw = base64.b64decode(b64)
    cipher = Cipher(algorithms.AES(AES_KEY), modes.CBC(AES_IV))
    dec = cipher.decryptor()
    out = dec.update(raw) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return (unpadder.update(out) + unpadder.finalize()).decode("utf-8")


def _sign(enc: str, seq: int, ts: int) -> str:
    msg = f"{ORIGIN}{enc}{seq}{ts}".encode()
    return hmac.new(AES_KEY, msg, hashlib.md5).hexdigest()


class NxcApi:
    """一个账号一个实例。"""

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str) -> None:
        self._session = session
        self._username = username
        self._password = password
        self.token: str | None = None
        self.uid: int | None = None
        self._seq = 0

    # ---------- 底层 ----------
    async def _request(
        self, method: str, path: str, payload: Any = None, auth: bool = True, _retry: bool = True
    ) -> Any:
        self._seq += 1
        seq = self._seq
        ts = int(time.time() * 1000)
        enc = _aes_encrypt(json.dumps(payload if payload is not None else {}, ensure_ascii=False))
        body = {"origin": ORIGIN, "data": enc, "seq": seq, "timeStamp": ts, "sig": _sign(enc, seq, ts)}
        headers = {"Content-Type": "application/json", "User-Agent": "okhttp/4.9.0"}
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        url = BASE_URL + path
        try:
            async with self._session.request(
                method, url, data=json.dumps(body), headers=headers, timeout=aiohttp.ClientTimeout(total=20)
            ) as resp:
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NxcError(f"网络错误: {err}") from err

        try:
            outer = json.loads(text)
        except json.JSONDecodeError as err:
            raise NxcError(f"响应非 JSON: {text[:120]}") from err

        ret = outer.get("ret")
        data = outer.get("data")
        if isinstance(data, str) and data:
            try:
                outer["data"] = json.loads(_aes_decrypt(data))
            except Exception:  # noqa: BLE001 - 解不开就保留原文
                outer["data"] = data

        if ret == 20000:
            return outer.get("data")

        msg = str(outer.get("msg") or "")
        expired = (
            ret == 50014
            or "token is expired" in msg
            or "token expired" in msg
            or "invalid token" in msg.lower()
        )
        if (expired or ret in (401, 403)) and _retry and auth:
            _LOGGER.info("token 失效 (ret=%s)，重新登录后重试", ret)
            await self.login()
            return await self._request(method, path, payload, auth, _retry=False)

        if ret in (401, 403) or expired:
            raise NxcAuthError(msg or "认证失败")
        raise NxcError(f"接口 {path} 失败: ret={ret} msg={outer.get('msg')}")

    # ---------- 业务 ----------
    async def login(self) -> None:
        name = self._username if self._username.startswith("+") else f"+86-{self._username}"
        data = await self._request(
            "POST", "/auth/passwd", {"name": name, "password": self._password, "setCookie": False}, auth=False
        )
        token = (data or {}).get("token")
        if not token:
            raise NxcAuthError("登录未返回 token")
        self.token = token
        self.uid = self._parse_uid(token)

    @staticmethod
    def _parse_uid(token: str) -> int | None:
        try:
            part = token.split(".")[1]
            part += "=" * (-len(part) % 4)
            return json.loads(base64.urlsafe_b64decode(part)).get("id")
        except Exception:  # noqa: BLE001
            return None

    async def get_user(self) -> dict:
        return await self._request("GET", f"/users/{self.uid}")

    async def get_device(self, did: int) -> dict:
        return await self._request("GET", f"/devices/{did}")

    async def get_station_devices(self, sid: int) -> list:
        return await self._request("GET", f"/stations/{sid}/devices")

    async def get_trades(self, did: int) -> list:
        return await self._request("GET", f"/devices/{did}/trades")

    async def get_nfc_list(self, did: int) -> dict:
        return await self._request("POST", f"/devices/{did}/nfc-list", {})

    async def get_plate_list(self, did: int) -> dict:
        return await self._request("POST", f"/devices/{did}/plate-list", {})

    async def get_whitelist(self, did: int) -> dict:
        return await self._request("POST", f"/devices/{did}/whitelist", {})

    async def get_share_code(self, did: int) -> str:
        return await self._request("GET", f"/devices/{did}/share_code")

    async def start_charge(self, did: int, plug: int = 0, strategy: int = 0, param: int = 0) -> None:
        await self._request("POST", f"/devices/{did}/start", {"plug": plug, "strategy": strategy, "param": param})

    async def stop_charge(self, did: int, plug: int = 0, reason: int = 1) -> None:
        await self._request("POST", f"/devices/{did}/stop", {"plug": plug, "reason": reason})

    async def set_alias(self, did: int, alias: str) -> None:
        await self._request("POST", f"/devices/{did}", {"alias": alias})

    async def get_regions(self) -> list:
        return await self._request("GET", "/regions")

"""数据隐私合规服务。

实现 CreatorFlow 的数据脱敏与本地化校验，符合《个人信息保护法》要求：
- 粉丝 ID / PII 哈希脱敏（SHA-256）
- 手机号 / 邮箱 / 姓名字段级脱敏
- 数据本地化校验（不出境）
- 粉丝画像匿名化存储
"""
import hashlib
import re
from typing import Any
from urllib.parse import urlparse


class PrivacyService:
    """隐私合规服务：提供静态脱敏与本地化校验工具方法。"""

    # 已知境外云服务商域名片段
    _OVERSEAS_DOMAIN_INDICATORS: tuple[str, ...] = (
        "google.com",
        "googleapis.com",
        "amazonaws.com",
        "rds.amazonaws.com",
        "azure.com",
        "azurewebsites.net",
        "cloudflare.com",
        "github.com",
        "herokuapp.com",
        "firebase.com",
        "digitalocean.com",
        "linode.com",
        "vultr.com",
    )

    # 境外常用顶级域名后缀（粗略判断）
    _OVERSEAS_TLDS: tuple[str, ...] = (".io", ".dev", ".app", ".ai", ".co", ".me", ".sh")

    @staticmethod
    def hash_fan_id(raw_fan_id: str, salt: str = "creatorflow") -> str:
        """对粉丝原始 ID 进行 SHA-256 哈希脱敏。

        Args:
            raw_fan_id: 粉丝原始 ID（平台 UID / openid 等）。
            salt: 盐值，默认 "creatorflow"。

        Returns:
            64 字符十六进制哈希字符串。
        """
        payload = f"{salt}:{raw_fan_id}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def hash_pii(pii: str, salt: str = "creatorflow") -> str:
        """通用 PII 脱敏（邮箱、手机号等）。

        Args:
            pii: 待脱敏的个人信息原文。
            salt: 盐值，默认 "creatorflow"。

        Returns:
            64 字符十六进制哈希字符串。
        """
        payload = f"{salt}:{pii}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def mask_phone(phone: str) -> str:
        """手机号脱敏：保留前 3 位与后 4 位，中间用 **** 替换。

        Args:
            phone: 原始手机号（如 13812341234）。

        Returns:
            脱敏后字符串（如 138****1234）。长度不足 7 位时全部掩码。
        """
        if not phone:
            return phone
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 7:
            return "*" * len(phone)
        return f"{digits[:3]}****{digits[-4:]}"

    @staticmethod
    def mask_email(email: str) -> str:
        """邮箱脱敏：保留本地名首字符，其余用 *** 替换。

        Args:
            email: 原始邮箱（如 zhangsan@example.com）。

        Returns:
            脱敏后字符串（如 z***@example.com）。
        """
        if not email or "@" not in email:
            return "*" * len(email) if email else email
        local, _, domain = email.partition("@")
        if not local:
            return f"@{domain}"
        return f"{local[0]}***@{domain}"

    @staticmethod
    def mask_name(name: str) -> str:
        """姓名脱敏：保留首字符，其余用 * 替换。

        Args:
            name: 原始姓名（如 张三丰）。

        Returns:
            脱敏后字符串（如 张**）。
        """
        if not name:
            return name
        if len(name) == 1:
            return "*"
        return name[0] + "*" * (len(name) - 1)

    @staticmethod
    def is_mainland_storage(db_url: str) -> bool:
        """检查数据库连接是否指向境内。

        localhost / 127.0.0.1 / 内网 IP 段视为境内；
        已知境外云域名与境外顶级域名后缀视为境外。

        Args:
            db_url: 数据库连接字符串或裸主机名。

        Returns:
            境内返回 True，境外返回 False。
        """
        if not db_url:
            return True

        candidate = db_url.strip()
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()

        # 裸主机名（无 scheme）时 urlparse 会把整串当 path
        if not host:
            host = candidate.lower().split("/")[0].split(":")[0]

        # 本地回环
        if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return True

        # 内网 IP 段：10.x / 172.16-31.x / 192.168.x
        if re.match(r"^10\.\d{1,3}\.\d{1,3}\.\d{1,3}$", host):
            return True
        if re.match(r"^192\.168\.\d{1,3}\.\d{1,3}$", host):
            return True
        if re.match(r"^172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}$", host):
            return True

        # 已知境外云服务商域名
        for indicator in PrivacyService._OVERSEAS_DOMAIN_INDICATORS:
            if indicator in host:
                return False

        # 境外常用顶级域名后缀
        for tld in PrivacyService._OVERSEAS_TLDS:
            if host.endswith(tld):
                return False

        # 默认：其他情况（含 .cn 域名、纯 IP 等）视为境内
        return True

    @staticmethod
    def validate_no_cross_border(
        data: dict, allowed_regions: list[str] | None = None
    ) -> bool:
        """递归检查数据中无境外传输标记。

        扫描 dict / list 中的 region / destination / cross_border 等字段，
        若值不在 allowed_regions 中则判定为存在出境风险。

        Args:
            data: 待校验的数据结构。
            allowed_regions: 允许的区域代码列表，默认 ["CN"]。

        Returns:
            无出境标记返回 True，存在出境标记返回 False。
        """
        if allowed_regions is None:
            allowed_regions = ["CN"]
        allowed_upper = {r.upper() for r in allowed_regions}

        region_keys = {
            "region",
            "destination",
            "destination_region",
            "cross_border",
            "cross_border_region",
            "transfer_region",
            "storage_region",
        }

        def _check(obj: Any) -> bool:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if isinstance(key, str) and key.lower() in region_keys:
                        if isinstance(value, str) and value.upper() not in allowed_upper:
                            return False
                    if not _check(value):
                        return False
                return True
            if isinstance(obj, list):
                return all(_check(item) for item in obj)
            return True

        return _check(data)

    @staticmethod
    def anonymize_fan_profile(profile: dict) -> dict:
        """粉丝画像脱敏：fan_id→hash、昵称→脱敏、位置→仅保留省级、年龄→年龄段。

        Args:
            profile: 原始粉丝画像 dict。

        Returns:
            脱敏后的画像 dict（不修改原对象）。
        """
        result: dict = dict(profile)

        # fan_id -> hash
        if "fan_id" in result and result["fan_id"] is not None:
            result["fan_id_hash"] = PrivacyService.hash_fan_id(str(result.pop("fan_id")))

        # 昵称 / 姓名 -> 脱敏
        for key in ("nickname", "name", "display_name"):
            if key in result and result[key]:
                result[key] = PrivacyService.mask_name(str(result[key]))

        # 位置 -> 仅保留省级（省 / 自治区 / 直辖市）
        if "location" in result and result["location"]:
            loc = str(result["location"])
            matched = re.match(r"^([\u4e00-\u9fa5]+?(省|自治区|市))", loc)
            result["location"] = matched.group(1) if matched else loc.split(" ")[0]

        # 年龄 -> 年龄段
        if "age" in result and result["age"] is not None:
            try:
                age = int(result["age"])
            except (TypeError, ValueError):
                age = None
            if age is not None:
                if age < 18:
                    result["age"] = "0-17"
                elif age < 25:
                    result["age"] = "18-24"
                elif age < 35:
                    result["age"] = "25-34"
                elif age < 45:
                    result["age"] = "35-44"
                elif age < 55:
                    result["age"] = "45-54"
                else:
                    result["age"] = "55+"

        # 手机号 / 邮箱字段脱敏
        for key in ("phone", "mobile", "telephone"):
            if key in result and result[key]:
                result[key] = PrivacyService.mask_phone(str(result[key]))
        for key in ("email", "mail"):
            if key in result and result[key]:
                result[key] = PrivacyService.mask_email(str(result[key]))

        return result

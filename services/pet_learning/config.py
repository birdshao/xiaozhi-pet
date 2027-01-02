"""Small literal .env loader; environment takes precedence, no shell expansion."""
from dataclasses import dataclass, field
import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, MultiFernet

GLM_KEY_RE = re.compile(r"[!-~]{16,256}")
GLM_MODEL_RE = re.compile(r"[a-z0-9][a-z0-9.-]{1,47}")
GEMINI_KEY_RE = re.compile(r"[!-~]{16,256}")
GEMINI_MODEL_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,63}")


def read_env(path):
    values = {}
    if not Path(path).exists():
        return values
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not key.strip().isidentifier():
            raise ValueError(f"Invalid .env assignment at line {number}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


@dataclass(frozen=True)
class Settings:
    database: str = "data/pet_learning.sqlite3"
    production: bool = False
    public_origin: str = ""
    trusted_proxy: str = ""
    totp_key: str = field(default="", repr=False)
    # Parent notes encryption key (D9, S3): separate from the TOTP and backup keys.
    notes_key: str = field(default="", repr=False)
    playground: bool = False
    # Voice-service identity (S5): a bearer token separate from every device token.
    voice_token: str = field(default="", repr=False)
    # Peers (IPs/CIDRs) allowed to call /v1/voice/*: the XiaoZhi container address in compose.
    voice_allowed_peers: str = "127.0.0.1,::1"
    # Parent-configured display timezone for "几点了" until S3 stores it per device.
    timezone: str = "Asia/Shanghai"
    # S6 open chat (ADR-015): Zhipu GLM key from providers.env; empty = open chat cannot be turned on.
    glm_api_key: str = field(default="", repr=False)
    glm_model: str = "glm-4.7-flash"
    # V26 Gemini Interactions API (primary brain, falls back to GLM when breaker trips).
    gemini_api_key: str = field(default="", repr=False)
    gemini_base_url: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_vision_enabled: bool = True
    # V12 live weather (Open-Meteo, no API key): fixed parent-configured location only.
    weather_city: str = "上海"
    weather_lat: float = 31.23
    weather_lon: float = 121.47

    @classmethod
    def load(cls, env_file=".env"):
        env = {**read_env(env_file), **os.environ}
        mode = env.get("KID_PET_ENV", "development")
        if mode not in {"development", "production"}:
            raise ValueError("KID_PET_ENV must be development or production")
        raw_glm_key = env.get("KID_PET_GLM_API_KEY", "")
        if not raw_glm_key:
            fallback_key = (env.get("XZ__LLM__ChatGLMLLM__api_key")
                            or env.get("XZ__LLM__CHATGLMLLM__API_KEY", ""))
            if fallback_key and GLM_KEY_RE.fullmatch(fallback_key):
                raw_glm_key = fallback_key
        raw_glm_model = env.get("KID_PET_GLM_MODEL", "")
        if not raw_glm_model:
            fallback_model = (env.get("XZ__LLM__ChatGLMLLM__model_name")
                              or env.get("XZ__LLM__CHATGLMLLM__MODEL_NAME", ""))
            if fallback_model and GLM_MODEL_RE.fullmatch(fallback_model):
                raw_glm_model = fallback_model
        settings = cls(
            database=env.get("KID_PET_DB", cls.database),
            production=mode == "production",
            public_origin=env.get("KID_PET_PUBLIC_ORIGIN", ""),
            trusted_proxy=env.get("KID_PET_TRUSTED_PROXY", ""),
            totp_key=env.get("KID_PET_TOTP_KEY", ""),
            notes_key=env.get("KID_PET_NOTES_KEY", ""),
            playground=env.get("KID_PET_ENABLE_PLAYGROUND") == "1",
            voice_token=env.get("KID_PET_VOICE_TOKEN", ""),
            voice_allowed_peers=env.get("KID_PET_VOICE_ALLOWED_PEERS", cls.voice_allowed_peers),
            timezone=env.get("KID_PET_TIMEZONE", cls.timezone),
            glm_api_key=raw_glm_key,
            glm_model=raw_glm_model or cls.glm_model,
            gemini_api_key=env.get("KID_PET_GEMINI_API_KEY", "").strip(),
            gemini_base_url=env.get("KID_PET_GEMINI_BASE_URL", "").strip().rstrip("/"),
            gemini_model=env.get("KID_PET_GEMINI_MODEL", "").strip() or cls.gemini_model,
            gemini_vision_enabled=env.get("KID_PET_GEMINI_VISION_ENABLED", "1").strip() != "0",
            weather_city=(env.get("KID_PET_WEATHER_CITY", "").strip() or cls.weather_city)[:12],
            weather_lat=cls._parse_coord(env.get("KID_PET_WEATHER_LAT"), cls.weather_lat, -90.0, 90.0),
            weather_lon=cls._parse_coord(env.get("KID_PET_WEATHER_LON"), cls.weather_lon, -180.0, 180.0),
        )
        settings.validate()
        return settings

    @staticmethod
    def _parse_coord(raw: str | None, default: float, lo: float, hi: float) -> float:
        if not raw:
            return default
        try:
            val = float(raw.strip())
        except ValueError:
            return default
        return val if lo <= val <= hi else default

    def validate(self):
        if self.totp_key:
            try:
                Fernet(self.totp_key.encode("ascii"))
            except (ValueError, UnicodeError):
                raise ValueError("KID_PET_TOTP_KEY must be a Fernet key") from None
        if self.notes_key:
            keys = self.notes_keys()
            if not keys:
                raise ValueError("KID_PET_NOTES_KEY must contain at least one Fernet key")
            try:
                for key in keys:
                    Fernet(key.encode("ascii"))
            except (ValueError, UnicodeError):
                raise ValueError("KID_PET_NOTES_KEY must be Fernet keys (comma separated; the first encrypts)") from None
            if len(set(keys)) != len(keys) or self.totp_key in keys:
                raise ValueError("KID_PET_NOTES_KEY must be distinct keys and differ from KID_PET_TOTP_KEY")
        if self.voice_token and not 32 <= len(self.voice_token) <= 256:
            raise ValueError("KID_PET_VOICE_TOKEN must contain 32-256 characters")
        self.voice_peer_networks()
        if self.glm_api_key and not GLM_KEY_RE.fullmatch(self.glm_api_key):
            raise ValueError("KID_PET_GLM_API_KEY must be 16-256 printable characters without spaces")
        if not GLM_MODEL_RE.fullmatch(self.glm_model):
            raise ValueError("KID_PET_GLM_MODEL must be a model name like glm-4.7-flash")
        if self.gemini_api_key and not GEMINI_KEY_RE.fullmatch(self.gemini_api_key):
            raise ValueError("KID_PET_GEMINI_API_KEY must be 16-256 printable characters without spaces")
        if not GEMINI_MODEL_RE.fullmatch(self.gemini_model):
            raise ValueError("KID_PET_GEMINI_MODEL must be a model name like gemini-4-hydrogen")
        if self.gemini_base_url:
            parsed_gem = urlsplit(self.gemini_base_url)
            if (parsed_gem.scheme not in {"https", "http"} or not parsed_gem.hostname
                    or parsed_gem.username or parsed_gem.password
                    or parsed_gem.query or parsed_gem.fragment):
                raise ValueError("KID_PET_GEMINI_BASE_URL must be an http(s) origin without query or credentials")
            if parsed_gem.scheme == "http":
                try:
                    ip = ipaddress.ip_address(parsed_gem.hostname)
                    if not (ip.is_private or ip.is_loopback):
                        raise ValueError("plain http KID_PET_GEMINI_BASE_URL must be a private or loopback IP")
                except ValueError:
                    raise ValueError("plain http KID_PET_GEMINI_BASE_URL must be a private or loopback IP") from None
        try:
            ZoneInfo(self.timezone)
        except (ValueError, OSError, KeyError):
            raise ValueError("KID_PET_TIMEZONE must be an IANA timezone name") from None
        if self.trusted_proxy:
            ipaddress.ip_address(self.trusted_proxy)
        if self.production:
            origin = urlsplit(self.public_origin)
            if (origin.scheme != "https" or not origin.hostname or origin.username
                    or origin.password or origin.query or origin.fragment
                    or origin.path not in {"", "/"}):
                raise ValueError("Production requires an HTTPS KID_PET_PUBLIC_ORIGIN")
            if origin.hostname in {"localhost", "0.0.0.0"} or origin.hostname.endswith(".localhost"):
                raise ValueError("Production KID_PET_PUBLIC_ORIGIN must not be a loopback name")
            if not self.totp_key or not self.trusted_proxy:
                raise ValueError("Production requires TOTP key and trusted proxy")
            if not self.notes_key:
                raise ValueError("Production requires KID_PET_NOTES_KEY (parent notes are encrypted at rest)")
        # Deployment/provider checks live in ops.check_deployment (admin check-config).

    def voice_peer_networks(self):
        try:
            networks = [ipaddress.ip_network(item.strip(), strict=False)
                        for item in self.voice_allowed_peers.split(",") if item.strip()]
        except ValueError:
            raise ValueError("KID_PET_VOICE_ALLOWED_PEERS must be IPs or CIDRs") from None
        if not networks:
            raise ValueError("KID_PET_VOICE_ALLOWED_PEERS must not be empty")
        return networks

    def cipher(self):
        if not self.totp_key:
            raise ValueError("KID_PET_TOTP_KEY is required for parent authentication")
        return Fernet(self.totp_key.encode("ascii"))

    def notes_keys(self):
        return [k.strip() for k in self.notes_key.split(",") if k.strip()]

    def notes_cipher(self):
        """Fail closed: without the key notes are unreadable and unwritable, never stored plain.

        Comma separated keys rotate: the first encrypts, every key can decrypt."""
        if not self.notes_key:
            raise ValueError("KID_PET_NOTES_KEY is required for parent notes")
        return MultiFernet([Fernet(k.encode("ascii")) for k in self.notes_keys()])

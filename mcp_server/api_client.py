"""Cliente REST de lectura para el proceso MCP."""

from dataclasses import dataclass, field
import asyncio
import logging
import os
import re
from urllib.parse import urlsplit

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError

DEFAULT_URL = "http://127.0.0.1:8000/api/v1"
MAX_BODY = 512 * 1024
TIMEOUT = 4.0
logger = logging.getLogger(__name__)

MESSAGES = {
    401: "credencial_invalida",
    403: "alcance_insuficiente",
    404: "recurso_no_encontrado",
    422: "filtros_invalidos",
}


@dataclass(frozen=True)
class Settings:
    base_url: str
    token: str = field(repr=False)

    @classmethod
    def from_environment(cls):
        token = os.getenv("MCP_API_TOKEN", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", token):
            raise ValueError("Defina MCP_API_TOKEN con una credencial de servicio de consulta.")
        try:
            u = urlsplit(os.getenv("MCP_API_BASE_URL", DEFAULT_URL))
            if (u.scheme != "http" or u.hostname not in ("127.0.0.1", "::1") or u.username or u.password
                    or u.path not in ("/api/v1", "/api/v1/") or u.query or u.fragment
                    or u.port not in range(1, 65536)):
                raise ValueError()
        except ValueError:
            raise ValueError("MCP_API_BASE_URL debe apuntar a HTTP en loopback, con puerto y ruta /api/v1.") from None
        host = "[::1]" if u.hostname == "::1" else "127.0.0.1"
        return cls(f"http://{host}:{u.port}/api/v1", token)


class ReadAPI:
    def __init__(self, settings):
        self.settings = settings

    async def get(self, path, schema, **params):
        params = {key: value for key, value in params.items() if value is not None}
        try:
            async with asyncio.timeout(TIMEOUT):
                async with httpx.AsyncClient(
                    timeout=TIMEOUT, trust_env=False, follow_redirects=False,
                    headers={"Authorization": f"Bearer {self.settings.token}", "Accept-Encoding": "identity"},
                ) as client:
                    async with client.stream("GET", self.settings.base_url + path, params=params) as response:
                        request_id = response.headers.get("X-Request-ID", "")
                        if not re.fullmatch(r"[a-f0-9]{32}", request_id):
                            request_id = "sin_id"
                        logger.info("consulta REST %s HTTP %s solicitud=%s", path, response.status_code, request_id)
                        if response.status_code != 200:
                            code = MESSAGES.get(response.status_code, "api_no_disponible")
                            raise ToolError(f"{code}: HTTP {response.status_code}; solicitud {request_id}")
                        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                            raise ToolError("respuesta_api_invalida")
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > MAX_BODY:
                                raise ToolError("respuesta_api_excede_limite")
            return TypeAdapter(schema).validate_json(body, strict=True)
        except (TimeoutError, httpx.TimeoutException):
            raise ToolError("api_tiempo_agotado") from None
        except httpx.HTTPError:
            raise ToolError("api_no_disponible") from None
        except ValidationError:
            raise ToolError("respuesta_api_invalida") from None

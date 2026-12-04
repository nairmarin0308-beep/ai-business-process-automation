"""Cliente HTTP local para la sesión de Streamlit."""

from hashlib import sha256
import json
import os
import re
from urllib.parse import urlsplit

import httpx


class APIError(Exception):
    def __init__(self, status, detail, fields=None, request_id=None):
        super().__init__(detail)
        self.status = status
        self.fields = fields or []
        self.request_id = request_id


def local_url(value, expected_path):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1") or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path.rstrip("/") != expected_path
                or parsed.port not in range(1, 65536)):
            raise ValueError()
    except ValueError:
        raise APIError(503, "La dirección configurada debe usar HTTP local y el puerto explícito.") from None
    host = "[::1]" if parsed.hostname == "::1" else "127.0.0.1"
    return f"http://{host}:{parsed.port}{expected_path}"


def action_key(path, value):
    payload = json.dumps([path, value], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "ui:" + sha256(payload.encode()).hexdigest()


class API:
    def __init__(self, token=""):
        self.base = local_url(os.getenv("UI_API_BASE_URL", "http://127.0.0.1:8000/api/v1"), "/api/v1")
        if token and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
            raise APIError(401, "El formato del token de acceso no es válido.")
        self.token = token

    def _request(self, method, path, key=None, timeout=8, **kwargs):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        if key:
            headers["Idempotency-Key"] = key
        try:
            with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                response = client.request(method, self.base + path, headers=headers, **kwargs)
        except httpx.TimeoutException:
            raise APIError(503, "FastAPI agotó el tiempo de espera. Puedes volver a intentar la misma operación.") from None
        except httpx.HTTPError:
            raise APIError(503, "FastAPI no está disponible en la dirección local configurada.") from None
        try:
            data = response.json()
        except ValueError:
            raise APIError(response.status_code, "FastAPI devolvió una respuesta no interpretable.") from None
        if not response.is_success:
            detail = data.get("detalle") if isinstance(data, dict) else None
            fields = data.get("campos") if isinstance(data, dict) else None
            raise APIError(response.status_code, detail or "La solicitud no pudo completarse.",
                           fields, response.headers.get("X-Request-ID"))
        return data, response.status_code

    def get(self, path, **query):
        return self._request("GET", path, params={key: val for key, val in query.items() if val is not None})[0]

    def post(self, path, payload=None, *, intent=None):
        key = action_key(path, {"contenido": payload, "intento": intent})
        model_extraction = path.endswith("/extraccion") and (payload or {}).get("metodo") == "modelo"
        return self._request("POST", path, key, timeout=125 if model_extraction else 8, json=payload)[0]

    def upload(self, name, content):
        key = action_key("/documentos", [name, sha256(content).hexdigest()])
        return self._request("POST", "/documentos", key, files={"archivo": (name, content)})

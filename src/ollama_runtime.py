"""Configuración reproducible del servidor Ollama portátil."""

from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
import re
import subprocess
import threading
from pathlib import Path

from src.db import ROOT
from src.evaluate_n8n import server

LOCAL = ROOT / ".ollama-local"
MODEL = "qwen3.5:4b-q4_K_M"
VERSION = "0.40.19"
URL = "http://127.0.0.1:11434"
MANIFEST = "d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04"
ZIP_HASH = "0114b9f103d783b96f14390cf7f11d0fa360040b3ee9941f370fdee503cca308"
EXE = LOCAL / "bin" / "ollama.exe"


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_assets():
    archive = LOCAL / f"ollama-v{VERSION}.zip"
    manifest = LOCAL / "model-official.json"
    assert file_hash(archive) == ZIP_HASH
    assert file_hash(manifest) == MANIFEST
    contents = json.loads(manifest.read_text(encoding="utf-8"))
    parts = [contents["config"], *contents["layers"]]
    for part in parts:
        match = re.fullmatch(r"sha256:([0-9a-f]{64})", part["digest"])
        assert match, "Digest inválido"
        blob = LOCAL / "models" / "blobs" / ("sha256-" + match[1])
        assert blob.stat().st_size == part["size"] and file_hash(blob) == match[1]
    print(f"ZIP y manifiesto verificados; {len(parts)} blobs oficiales, {sum(p['size'] for p in parts)} bytes.")


def environment():
    # Go usa USERPROFILE en Windows para escribir las claves de primer arranque.
    profile = LOCAL / "profile"
    profile.mkdir(parents=True, exist_ok=True)
    return {
        **os.environ, "USERPROFILE": str(profile),
        "OLLAMA_MODELS": str(LOCAL / "models"), "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_NO_CLOUD": "1", "OLLAMA_CONTEXT_LENGTH": "4096", "OLLAMA_NUM_PARALLEL": "1",
        "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_KEEP_ALIVE": "10m", "OLLAMA_FLASH_ATTENTION": "1",
        "OLLAMA_DEBUG_LOG_REQUESTS": "0",
    }


@contextmanager
def running(client, log):
    assert EXE.is_file(), "Falta el ejecutable portátil verificado"
    with server([str(EXE), "serve"], environment(), log, URL + "/api/version", client):
        assert client.get(URL + "/api/version").json()["version"] == VERSION
        tags = client.get(URL + "/api/tags").json()["models"]
        assert len(tags) == 1 and tags[0]["name"] == MODEL and tags[0]["digest"] == MANIFEST
        yield


def sample():
    """Medidas del sistema completo. El efecto de otros procesos se conserva como limitación."""
    memory = (ctypes.c_uint32 * 16)()
    memory[0] = ctypes.sizeof(memory)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        raise OSError("Sin datos de memoria de Windows")
    total = ctypes.c_ulonglong.from_address(ctypes.addressof(memory) + 8).value
    free = ctypes.c_ulonglong.from_address(ctypes.addressof(memory) + 16).value
    process = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
        capture_output=True, encoding="utf-8", check=True, timeout=4, creationflags=0x08000000,
    )
    vram, gpu = map(int, process.stdout.splitlines()[0].split(","))
    return {"ram_mib": round((total - free) / 2**20, 2), "vram_mib": vram, "gpu_pct": gpu}


@contextmanager
def monitor():
    stop = threading.Event()
    samples = [sample()]

    def collect():
        while not stop.wait(0.5):
            try:
                samples.append(sample())
            except (OSError, ValueError, subprocess.SubprocessError):
                pass

    thread = threading.Thread(target=collect, daemon=True)
    thread.start()
    try:
        yield samples
    finally:
        stop.set()
        thread.join(timeout=5)
        samples.append(sample())

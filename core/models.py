"""Pinned first-run downloads. Only verified files become available to inference."""

from functools import lru_cache
import hashlib
from pathlib import Path
import shutil

import anyio
from filelock import FileLock
import httpx

from core.search import SearchSetupError
from core.settings import MODELS_DIR, SearchSettings

BGE = "Xenova/bge-m3"
BGE_REV = "4de13258303883538bd53b696b452bf8099f0858"
BGE_FILES = {
    "tokenizer.json": (17082821, "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790"),
    "onnx/model_int8.onnx": (568456694, "a206e10e995aa2a833924bcd725ba5dd6c3425cd34bac3cf2b5677cd2a1c51d6"),
}
MINILM_REV = "a09144355adeed5f58c8ed011d209bf8ee5a1fec"
MINILM_FILES = {
    "config.json": (824, "d827779a72d27ae68cf878a6fc2e954542663fe21ca515d9f4783fc96be2d37e"),
    "special_tokens_map.json": (125, "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3"),
    "tokenizer.json": (711396, "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"),
    "tokenizer_config.json": (1242, "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53"),
    "onnx/model.onnx": (90992115, "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870"),
}
WHISPER_REV = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
WHISPER_FILES = {
    "config.json": (2309, "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"),
    "model.bin": (145217532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
    "tokenizer.json": (2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    "vocabulary.txt": (459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
}


@lru_cache(maxsize=64)
def _digest(path, modified):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified(path, spec):
    size, expected = spec
    return path.is_file() and path.stat().st_size == size and _digest(path, path.stat().st_mtime_ns) == expected


def _groups(root):
    reranker = SearchSettings.reranker_model
    cache = root / "reranker" / ("models--" + reranker.replace("/", "--"))
    return [
        ("BGE-M3", BGE, BGE_REV, BGE_FILES, root / "bge-m3"),
        ("MiniLM", reranker, MINILM_REV, MINILM_FILES, cache / "snapshots" / MINILM_REV),
        ("Whisper Base", "Systran/faster-whisper-base", WHISPER_REV, WHISPER_FILES, root / "whisper-base"),
    ]


def model_status(root=None):
    """Report per-model readiness, downloaded bytes and incomplete parts."""
    root = root or MODELS_DIR
    components = []
    partial = []
    for label, _, _, files, folder in _groups(root):
        done = total = 0
        ready = True
        for name, spec in files.items():
            size = spec[0]
            total += size
            target = folder / name
            part = target.with_name(target.name + ".part")
            if verified(target, spec):
                done += size
            else:
                ready = False
                if part.is_file():
                    done += min(part.stat().st_size, size)
                    partial.append({"name": f"{label}/{name}.part", "bytes": part.stat().st_size})
        components.append({"name": label, "ready": ready,
                           "downloaded_bytes": done, "total_bytes": total})
    return {"components": components,
            "downloaded_bytes": sum(c["downloaded_bytes"] for c in components),
            "total_bytes": sum(c["total_bytes"] for c in components),
            "partial_files": partial}


async def _fetch(client, url, target, spec, progress):
    size, _ = spec
    part = target.with_name(target.name + ".part")
    offset = part.stat().st_size if part.exists() else 0
    if offset >= size:
        if verified(part, spec):
            part.replace(target)
            return
        offset = 0
    if shutil.disk_usage(target.parent).free < size - offset:
        raise SearchSetupError("Not enough disk space for local models. Free space and retry.")
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    async with client.stream("GET", url, headers=headers) as response:
        response.raise_for_status()
        if response.status_code == 200:
            offset = 0
        elif (response.status_code != 206 or
              response.headers.get("content-range") != f"bytes {offset}-{size-1}/{size}"):
            raise SearchSetupError("Unexpected download range. Retry model setup.")
        with part.open("ab" if offset else "wb") as out:
            async for block in response.aiter_bytes(256 * 1024):
                offset += len(block)
                if offset > size:
                    raise SearchSetupError("Unexpected model size. Retry model setup.")
                out.write(block)
                progress(offset, size)
    if not verified(part, spec):
        if offset == size:
            part.unlink()
        raise SearchSetupError("Incomplete or invalid model download. Retry model setup.")
    part.replace(target)


async def _install(root, stage):
    async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(180, connect=15)) as client:
        for label, repo, revision, files, folder in _groups(root):
            stage({"message": f"Checking {label}…", "step": label})
            for name, spec in files.items():
                target = folder / name
                if verified(target, spec):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)

                def progress(done, total):
                    stage({"message": f"Downloading {label} · {name} · {done * 100 // total}%",
                           "step": label, "completed": done, "total": total})

                progress(0, spec[0])
                await _fetch(client, f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
                             target, spec, progress)
            if revision == MINILM_REV:
                ref = folder.parents[1] / "refs" / "main"
                if not ref.exists() or ref.read_text().strip() != revision:
                    ref.parent.mkdir(parents=True, exist_ok=True)
                    ref.with_suffix(".part").write_text(revision, encoding="ascii")
                    ref.with_suffix(".part").replace(ref)


def install(stage, root=None):
    root = root or MODELS_DIR
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(root / "setup.lock", timeout=0):
        status = model_status(root)
        needed = status["total_bytes"] - status["downloaded_bytes"]
        free = shutil.disk_usage(root).free
        if needed > free:
            shortfall = (needed - free + 1048575) // 1048576
            raise SearchSetupError(
                f"Not enough disk space for local models. Free at least {shortfall} MB and retry. "
                "Open Settings → Storage to check disk space.")
        try:
            anyio.run(_install, root, stage)
        except httpx.HTTPError as error:
            raise SearchSetupError("Model download interrupted. Check your connection and retry.") from error

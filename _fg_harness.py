"""task-b1 验收脚本共享底座（仅标准库做 HTTP/进程编排）。

职责：
- ``http_request``：用 urllib 调 Freezegrip API，把 4xx 也变成 (status, payload)；
- ``obtain_api``：优先用环境变量 ``FREEZEGRIP_API`` 指定的外部 API；否则探测
  本机 14300；都没有就用带 fastapi/uvicorn 的 Python 起一个**独立临时库**的
  uvicorn（自动发现 /workspace/.venv、/tmp/fgvenv 等），脚本退出即收掉；
- ``ManagedApi``：显式托管一个 API 子进程，支持 ``kill()``（SIGKILL 进程组）
  与 ``restart()``，供 fixtures/die_api_mid_write.py 做杀进程再起演练；
- ``assert_*`` 与 ``Checks``：轻量断言收集，失败抛 ``AssertionError``，
  由各脚本主函数捕获并以非零退出码收尾。

所有验收脚本都从 /workspace 根运行（脚本目录自动入 sys.path），
fixtures 下的脚本会自行把 /workspace 插入 sys.path。
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
DEFAULT_PORT = 14300
HEALTH_PATH = "/api/健康"


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class ApiConnectionError(RuntimeError):
    pass


def http_request(
    method: str,
    path: str,
    body: Any = None,
    *,
    base: str | None = None,
    timeout: float = 30.0,
) -> tuple[int, Any]:
    """发起 JSON 请求；返回 (http_status, parsed_json_or_text)。

    网络层连不上时抛 :class:`ApiConnectionError`（杀进程演练里请求线程会捕获）。
    """
    base = (base or os.environ.get("FREEZEGRIP_API") or f"http://127.0.0.1:{DEFAULT_PORT}").rstrip("/")
    url = base + path
    # urllib 要求请求目标为 ASCII；中文路由（/api/健康 等）按 UTF-8 百分号编码，
    # 服务端 Starlette 会解码后再匹配中文路由。
    parts = urlsplit(url)
    url = urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            quote(parts.path, safe="/"),
            quote(parts.query, safe="=&%+,"),
            parts.fragment,
        )
    )
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, _parse_body(raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return e.code, _parse_body(raw)
    except (urllib.error.URLError, ConnectionError, OSError) as e:
        raise ApiConnectionError(f"{method} {path} -> {base}: {e}") from e


def _parse_body(raw: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return {"detail": raw}


def wait_health(base: str, timeout: float = 40.0, interval: float = 0.25) -> None:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            status, payload = http_request("GET", HEALTH_PATH, base=base, timeout=3)
            if status == 200 and isinstance(payload, dict):
                return
        except ApiConnectionError as e:
            last = e
        time.sleep(interval)
    raise RuntimeError(f"API 未在 {timeout}s 内就绪：{base}（last={last}）")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# --------------------------------------------------------------------------- #
# Python 解释器发现（需要能 import fastapi/uvicorn 来托管 API）
# --------------------------------------------------------------------------- #
_PY_CACHE: str | None = None


def api_python() -> str:
    """返回一个能跑 uvicorn 的解释器路径；找不到则尝试在 /workspace/.venv 自建。"""
    global _PY_CACHE
    if _PY_CACHE:
        return _PY_CACHE
    candidates: list[str] = []
    env_py = os.environ.get("FREEZEGRIP_PYTHON")
    if env_py:
        candidates.append(env_py)
    candidates.extend(
        [
            str(ROOT / ".venv" / "bin" / "python"),
            str(ROOT / "backend" / ".venv" / "bin" / "python"),
            "/tmp/fgvenv/bin/python",
            shutil.which("python3") or "python3",
            sys.executable,
        ]
    )
    seen: set[str] = set()
    for py in candidates:
        if not py or py in seen:
            continue
        seen.add(py)
        if not Path(py).exists() and shutil.which(py) is None:
            continue
        if _python_has_deps(py):
            _PY_CACHE = py
            return py

    # 兜底：用系统 python 在工作区建 venv 并安装后端依赖（仅在找不到现成环境时）。
    venv_py = ROOT / ".venv" / "bin" / "python"
    try:
        subprocess.run(
            [shutil.which("python3") or "python3", "-m", "venv", str(ROOT / ".venv")],
            capture_output=True,
            text=True,
            timeout=120,
        )
        subprocess.run(
            [str(venv_py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
             "-r", str(BACKEND_DIR / "requirements.txt")],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if venv_py.exists() and _python_has_deps(str(venv_py)):
            _PY_CACHE = str(venv_py)
            return _PY_CACHE
    except (OSError, subprocess.SubprocessError):
        pass
    raise RuntimeError(
        "找不到带 fastapi/uvicorn 的 Python；可设置 FREEZEGRIP_PYTHON 指向已安装 "
        "backend/requirements.txt 的解释器，或先创建 /workspace/.venv"
    )


def _python_has_deps(py: str) -> bool:
    try:
        r = subprocess.run(
            [py, "-c", "import fastapi, uvicorn; print('ok')"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and "ok" in r.stdout


# --------------------------------------------------------------------------- #
# 托管 API 子进程
# --------------------------------------------------------------------------- #
@dataclass
class ExternalApi:
    base: str
    managed: bool = False

    def close(self) -> None:  # 外部 API 不由脚本收掉
        return None


class ManagedApi:
    """以独立临时 SQLite 库托管一个 uvicorn 进程。

    支持故障演练：:meth:`kill` 发 SIGKILL 到整个进程组（模拟 API 被杀），
    :meth:`restart` 用同一 db/端口重新拉起（可更换故障环境变量）。
    """

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        port: int | None = None,
        fault_env: dict[str, str] | None = None,
        python: str | None = None,
        keep_dir: bool = False,
    ) -> None:
        self.tmp_dir: Path | None = None
        if db_path is None:
            self.tmp_dir = Path(tempfile.mkdtemp(prefix="fg-task-b1-"))
            db_path = self.tmp_dir / "freezegrip.db"
        self.db_path = Path(db_path)
        self.port = port or free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.python = python or api_python()
        self.fault_env = dict(fault_env or {})
        self.keep_dir = keep_dir
        self.proc: subprocess.Popen | None = None
        self._log_fh = None
        self.log_path = self.db_path.parent / "api-uvicorn.log"

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["FREEZEGRIP_DB"] = str(self.db_path)
        # 让 app 包（backend/）与根级 write_hold_buffer/write_reject_gate 都可导入。
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + str(BACKEND_DIR) + (
            os.pathsep + existing_pp if existing_pp else ""
        )
        env.update(self.fault_env)
        return env

    def start(self) -> "ManagedApi":
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_fh = open(self.log_path, "ab")  # noqa: SIM115 - 生命周期随进程
        self.proc = subprocess.Popen(
            [
                self.python,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND_DIR),
            env=self._env(),
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        wait_health(self.base, timeout=45)
        return self

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def kill(self) -> None:
        """SIGKILL 整个进程组（不做优雅退出，模拟「杀 API」）。"""
        if self.proc is None:
            return
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            try:
                self.proc.kill()
            except OSError:
                pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.kill()
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None

    def restart(self, fault_env: dict[str, str] | None = None) -> "ManagedApi":
        self.stop()
        if fault_env is not None:
            self.fault_env = dict(fault_env)
        return self.start()

    def close(self) -> None:
        self.stop()
        if self.tmp_dir is not None and not self.keep_dir:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def __enter__(self) -> "ManagedApi":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


@dataclass
class ApiHandle:
    """脚本统一使用的 API 句柄：要么外部，要么自托管。"""

    base: str
    managed: ManagedApi | None = None

    def request(self, method: str, path: str, body: Any = None, **kw: Any):
        return http_request(method, path, body, base=self.base, **kw)

    def get(self, path: str, **kw: Any):
        return self.request("GET", path, **kw)

    def post(self, path: str, body: Any = None, **kw: Any):
        return self.request("POST", path, body, **kw)

    def put(self, path: str, body: Any = None, **kw: Any):
        return self.request("PUT", path, body, **kw)

    def close(self) -> None:
        if self.managed is not None:
            self.managed.close()


def obtain_api(*, spawn_isolated: bool = True) -> ApiHandle:
    """获得一个可用 API 句柄。

    - 显式设置 ``FREEZEGRIP_API`` 时连接外部 API（如 docker compose 起的
      14300 栈），脚本用快照/袋号做相对断言；
    - 默认（验收脚本的标准跑法）每个脚本自托管一个**独立临时库**的 API，
      固定写袋号（write-hold-yi/write-hold-jia）在各脚本间互不撞车，
      且不会改动任何常驻库。
    """
    external = os.environ.get("FREEZEGRIP_API")
    if external:
        base = external.rstrip("/")
        wait_health(base, timeout=20)
        return ApiHandle(base=base)
    if not spawn_isolated:
        raise RuntimeError("未设置 FREEZEGRIP_API 且不允许自托管 API")
    managed = ManagedApi().start()
    return ApiHandle(base=managed.base, managed=managed)


# --------------------------------------------------------------------------- #
# 断言/报告
# --------------------------------------------------------------------------- #
class Checker:
    def __init__(self, name: str) -> None:
        self.name = name
        self.passed = 0
        self.failures: list[str] = []

    def ok(self, condition: bool, label: str, detail: Any = None) -> None:
        if condition:
            self.passed += 1
            print(f"  [PASS] {label}")
        else:
            msg = f"{label}" + (f" :: {detail!r}" if detail is not None else "")
            self.failures.append(msg)
            print(f"  [FAIL] {msg}")

    def eq(self, actual: Any, expected: Any, label: str) -> None:
        self.ok(actual == expected, f"{label}（实际={actual!r}，期望={expected!r}）")

    def summary(self) -> bool:
        print(
            f"\n==== {self.name}：通过 {self.passed} 项，失败 {len(self.failures)} 项 ===="
        )
        for f in self.failures:
            print(f"  - {f}")
        return not self.failures


def run_script(name: str, main_fn) -> int:
    """脚本入口包装：统一打印结论、捕获异常、返回退出码。"""
    print(f"\n########## {name} ##########")
    try:
        result = main_fn()
        if result is None:
            return 0
        return int(result)
    except Exception as e:  # noqa: BLE001 - 验收脚本需要把任何异常转成非零退出
        print(f"\n[ERROR] {name} 执行异常：{type(e).__name__}: {e}")
        import traceback

        traceback.print_exc()
        return 1

# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Run redapp credential-bearing commands in a persistent Linux user service."""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
import uuid


COMMANDS = ("login", "whoami", "config", "list", "status", "history", "upload", "preview", "submit", "edit")
FIELDS = ("userCode", "authorizeH5Url", "qrCodePath", "expiresAt")
SCRIPT = Path(__file__).resolve()


class SafeError(Exception):
    """A diagnostic that contains no upstream payload values."""


def mountpoints():
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        field = line.split()[4]
        yield re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), field)


def credential_stamp(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise SafeError("凭据路径须为普通文件")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def preflight(path):
    if path.parent != path.parent.resolve():
        raise SafeError("凭据目录须使用规范路径，已中止")
    if str(path) in mountpoints():
        raise SafeError("credentials.json 是单文件挂载点，已中止")
    probes = []
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        existing = credential_stamp(path)
        if os.statvfs(path.parent).f_flag & os.ST_RDONLY or (
            existing and not os.access(path, os.W_OK)
        ):
            raise SafeError("凭据路径不可写，已中止")
        parent = path.parent.stat()
        if (existing and parent.st_mode & stat.S_ISVTX
                and os.geteuid() not in (0, parent.st_uid, path.stat().st_uid)):
            raise SafeError("凭据目录的 sticky bit 阻止替换，已中止")
        for _ in range(2):
            fd, probe = tempfile.mkstemp(prefix=".redapp-write-test-", dir=path.parent)
            probes.append(probe)
            os.close(fd)
        os.replace(*probes)
        probes.pop(0)
    except OSError as exc:
        raise SafeError("凭据目录原子写回预检失败，已中止") from exc
    finally:
        if probes and quiet(["trash-put", "--", *probes]):
            raise SafeError("无法将无凭据的写回探针移入回收站")


def protocol_payload(line, prefix):
    try:
        value = json.loads(line.removeprefix(prefix))
    except ValueError as exc:
        raise SafeError(f"{prefix} JSON 无法解析") from exc
    if not isinstance(value, dict):
        raise SafeError(f"{prefix} 必须包含 JSON 对象")
    return value


def valid_png(path):
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as png:
            if not stat.S_ISREG(os.fstat(png.fileno()).st_mode):
                return False
            if png.read(16) != b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR":
                return False
            png.seek(-12, os.SEEK_END)
            return png.read() == b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
    except OSError:
        return False


def checked_prompt(value, credential_dir):
    if value.get("type") != "auth_device_code":
        raise SafeError("PROMPT 类型不受支持")
    for key in FIELDS[:3]:
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise SafeError(f"PROMPT 缺少有效的 {key}")
    try:
        url = urlsplit(value["authorizeH5Url"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError
    except ValueError as exc:
        raise SafeError("authorizeH5Url 须为 HTTPS 网页授权链接") from exc
    qr = Path(value["qrCodePath"])
    if not qr.is_absolute() or qr != credential_dir / "auth-qr.png" or not valid_png(qr):
        raise SafeError("qrCodePath 须指向本轮可读的二维码文件")
    expiry = value.get("expiresAt")
    try:
        if "expiresAt" in value:
            if not isinstance(expiry, str):
                raise ValueError
            deadline = datetime.fromisoformat(expiry)
            if deadline.tzinfo is None:
                raise ValueError
        else:
            milliseconds = value.get("expiresAtMs")
            if "expiresAtMs" not in value:
                # 1.0.6 writes milliseconds to the original CLI session before emitting PROMPT.
                pending = json.loads((credential_dir / "pending-auth.json").read_bytes())
                if any(pending.get(key) != value[key] for key in FIELDS[:2]):
                    raise ValueError
                milliseconds = pending.get("expiresAtMs")
            if type(milliseconds) is not int:
                raise ValueError
            deadline = datetime.fromtimestamp(milliseconds / 1000, timezone.utc)
            expiry = deadline.isoformat(timespec="milliseconds")
    except (ValueError, OSError, OverflowError, AttributeError) as exc:
        raise SafeError("PROMPT 缺少有效的绝对截止时间 expiresAt") from exc
    if deadline.timestamp() <= time.time():
        raise SafeError("授权提示已过期")
    fields = {key: value[key] for key in FIELDS[:3]}
    return {"type": "auth_device_code", **fields, "expiresAt": expiry}, deadline.timestamp()


def quiet(argv):
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, check=False).returncode


def service(job_id):
    return f"redapp-safe-{job_id}.service"


def alive(job_id):
    return not quiet(["systemctl", "--user", "is-active", "--quiet", service(job_id)])


def prompt_address(job_id):
    return f"\0redapp-safe-{os.getuid()}-{job_id}"


@contextmanager
def prompt_socket(job_id, fields, deadline, process):
    """Keep the original interaction fields in memory for this live task only."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(prompt_address(job_id))
        server.listen()
        server.settimeout(0.2)
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                try:
                    client, _ = server.accept()
                except TimeoutError:
                    continue
                with client:
                    try:
                        peer = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                        _, uid, _ = struct.unpack("3i", peer)
                        if uid == os.getuid() and time.time() < deadline and process.poll() is None:
                            client.settimeout(0.2)
                            client.sendall(json.dumps(fields, ensure_ascii=False).encode())
                    except OSError:
                        continue

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()


def job_snapshot(job):
    return json.loads((job / "state.json").read_bytes())


def save(job, state, **fields):
    value = {"taskId": job.name, "service": service(job.name), **job_snapshot(job), "state": state, **fields}
    tmp = job / "state.next"
    tmp.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(job / "state.json")


def public_result(value):
    if isinstance(value, dict):
        return {key: public_result(item) for key, item in value.items()
                if not re.search(r"token|secret|password|credential|cookie|user.?code|authorization.?code"
                                 r"|device.?code|authorize.*url|code.?verifier|^authorization$",
                                 key, re.I)
                and key not in {"message", "msg"}}
    if isinstance(value, list):
        return [public_result(item) for item in value]
    return value


def consume(process, job, credentials, command, before):
    result = None
    seen_prompt = False
    with ExitStack() as stack:
        for line in process.stdout:
            if line.startswith("PROMPT:"):
                if seen_prompt or result is not None:
                    raise SafeError("同一任务收到重复或迟到的 PROMPT")
                payload = protocol_payload(line, "PROMPT:")
                fields, deadline = checked_prompt(payload, credentials.parent)
                stack.enter_context(prompt_socket(job.name, fields, deadline, process))
                save(job, "awaiting_authorization", expiresAt=fields["expiresAt"])
                seen_prompt = True
            elif line.startswith("RESULT_JSON:"):
                if result is not None:
                    raise SafeError("同一任务返回了多个 RESULT_JSON")
                result = protocol_payload(line, "RESULT_JSON:")
        exit_code = process.wait()
        if result is None:
            raise SafeError("CLI 未返回 RESULT_JSON，本次操作结果待核对")
        safe = public_result(result)
        after = credential_stamp(credentials)
        written = after is not None and before != after
        if exit_code or result.get("status") not in {"ok", "dry_run", "submitted"}:
            save(job, "failed", result=safe, credentialsWritten=written)
            return 1
        if seen_prompt and not written:
            raise SafeError("授权后未检测到同一凭据路径的写回")
        if command == "login" and after is None:
            raise SafeError("登录结束后找不到凭据文件")
        if command == "whoami":
            masked = result.get("credentials") or {}
            safe["credentials"] = {"loggedIn": masked.get("loggedIn") is True}
            for key in ("openId", "userId", "expireTimeMs"):
                if isinstance(masked.get(key), str):
                    safe["credentials"][key] = masked[key]
        if command == "preview" and result["status"] == "ok":
            data = result.get("data") or {}
            qr_path = data.get("qrCodePath")
            if (not isinstance(data.get("previewUrl"), str) or not data["previewUrl"].strip()
                    or not isinstance(qr_path, str) or not valid_png(Path(qr_path))):
                save(job, "incomplete", result=safe, credentialsWritten=written,
                     error="预览回执缺少链接或二维码，请先核对远端结果")
                return 1
        save(job, "completed", result=safe, credentialsWritten=written)
    return 0


def worker(job, cli, node, home, environment, device, inode, command, cli_args):
    credentials = (home / "beta" if environment == "beta" else home) / "credentials.json"
    try:
        parent = credentials.parent.stat()
        if (parent.st_dev, parent.st_ino) != (int(device), int(inode)):
            raise SafeError("调用方与后台服务的凭据目录不同，已中止")
        preflight(credentials)
        lock_path = credentials.parent / ".redapp-safe.lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise SafeError("同一凭据目录已有托管任务，请继续原任务") from exc
            env = {**os.environ, "SKILLHUB_UPLOAD_HOME": str(home), "SKILLHUB_CLI_LOG_URL": ""}
            for key in ("SKILLHUB_UPLOAD_API_BASE", "REDAPP_SOURCE"):
                env.pop(key, None)
            before = credential_stamp(credentials)
            argv = [node, str(SCRIPT.with_suffix(".mjs")), cli, sys.executable, str(credentials), str(job),
                    command, "--env", environment, "--agent", *cli_args]
            with subprocess.Popen(argv, env=env, text=True, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as process:
                try:
                    return consume(process, job, credentials, command, before)
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
    except (SafeError, OSError) as exc:
        error = str(exc) if isinstance(exc, SafeError) else "托管任务无法启动或读取本地结果"
        save(job, "failed", error=error)
        return 1


def show(job, show_prompt=False):
    value = job_snapshot(job)
    running = alive(job.name)
    if value["state"] in {"starting", "awaiting_authorization"} and not running:
        value = job_snapshot(job)
        if value["state"] in {"starting", "awaiting_authorization"}:
            value.update(state="interrupted", error="原服务已停止，结果待核对")
    value["serviceActive"] = running
    if show_prompt and running and value["state"] == "awaiting_authorization":
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(2)
            try:
                client.connect(prompt_address(job.name))
                with client.makefile("rb") as stream:
                    data = stream.read(65536)
            except OSError:
                data = b""
        if data and alive(job.name) and job_snapshot(job)["state"] == "awaiting_authorization":
            print("PROMPT:" + data.decode())
        else:
            raise SafeError("授权提示已过期或任务已变化，请查询原任务状态")
    print(json.dumps({key: item for key, item in value.items() if key != "result"}, ensure_ascii=False))
    if "result" in value:
        print("RESULT_JSON:" + json.dumps(value["result"], ensure_ascii=False))
    return int(value["state"] in {"failed", "incomplete", "interrupted"})


def main():
    if sys.argv[1:2] == ["_check"]:
        preflight(Path(sys.argv[2]))
        if len(sys.argv) == 4:
            value = job_snapshot(Path(sys.argv[3]))
            if (value["state"] != "awaiting_authorization"
                    or datetime.fromisoformat(value["expiresAt"]).timestamp() <= time.time()):
                raise SafeError("原授权提示未通过验证或已过期")
        return 0
    if sys.argv[1:2] == ["_worker"]:
        _, _, job, cli, node, home, environment, device, inode, command, *flags = sys.argv
        return worker(Path(job), cli, node, Path(home), environment, device, inode, command, flags)

    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    start = modes.add_parser("start")
    start.add_argument("--env", choices=("prod", "beta"), default="prod")
    start.add_argument("--cli", default="redapp", help="npm redapp executable selected by the version gate")
    start.add_argument("command", choices=COMMANDS)
    start.add_argument("flags", nargs=argparse.REMAINDER)
    status = modes.add_parser("status")
    status.add_argument("task_id", type=lambda value: uuid.UUID(value).hex)
    status.add_argument("--show-prompt", action="store_true", help="show ephemeral fields in a private channel")
    args = parser.parse_args()
    runtime = Path(f"/run/user/{os.getuid()}")
    root = runtime / "redapp-safe"
    if args.mode == "status":
        return show(root / args.task_id, args.show_prompt)

    home = Path(os.environ.get("SKILLHUB_UPLOAD_HOME") or Path.home() / ".skillhub-upload").resolve()
    credentials = (home / "beta" if args.env == "beta" else home) / "credentials.json"
    if not shutil.which("trash-put"):
        raise SafeError("需要 trash-put 回收写回探针")
    preflight(credentials)
    if any(flag.split("=", 1)[0] in {"--env", "--agent", "--cancel", "--", "--help"}
           for flag in args.flags):
        raise SafeError("--env 由封装选择，封装自动提供 --agent")
    if args.command == "preview" and "--dry-run" not in args.flags and not any(
        flag.split("=", 1)[0] == "--qr-out" for flag in args.flags
    ):
        raise SafeError("确认执行预览前须指定 --qr-out")
    cli, node = shutil.which(args.cli), shutil.which("node")
    if not cli or not node:
        raise SafeError("找不到已验证的 npm redapp 入口或 Node.js")
    if not runtime.is_dir() or quiet(["systemctl", "--user", "show-environment"]):
        raise SafeError("systemd 用户服务不可用，未启动授权任务")
    root.mkdir(mode=0o700, exist_ok=True)
    job = root / uuid.uuid4().hex
    job.mkdir(mode=0o700)
    (job / "state.json").write_text("{}", encoding="utf-8")
    save(job, "starting", command=args.command, environment=args.env)
    parent = credentials.parent.stat()
    command = ["systemd-run", "--user", "--quiet", "--collect", "--unit", service(job.name),
               "--property=Type=exec", "--property=UMask=0077", "--property=StandardOutput=null",
               "--property=StandardError=null", f"--working-directory={Path.cwd()}",
               f"--setenv=PATH={os.environ.get('PATH', os.defpath)}", "--",
               sys.executable, str(SCRIPT), "_worker", str(job), str(Path(cli).resolve()),
               str(Path(node).absolute()), str(home), args.env, str(parent.st_dev), str(parent.st_ino),
               args.command, *args.flags]
    if quiet(command):
        save(job, "failed", error="systemd 用户服务启动失败")
    for _ in range(50):
        if job_snapshot(job)["state"] != "starting" or not alive(job.name):
            break
        time.sleep(0.1)
    return show(job)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (SafeError, OSError) as exc:
        print(str(exc) if isinstance(exc, SafeError) else "无法读取任务或访问运行环境", file=sys.stderr)
        sys.exit(1)

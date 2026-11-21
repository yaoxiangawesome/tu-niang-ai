"""一键开关桌面人偶：正在跑就关掉（连后台服务一起），没跑就起来。"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
APP = HERE.parent
DOLL = HERE / "兔娘人偶.py"
PIDF = HERE / "doll.pid"
SERVER_PIDF = APP / "server.pid"
NO_WIN = 0x08000000


def alive(pid: int) -> bool:
    try:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                           capture_output=True, text=True, timeout=8, creationflags=NO_WIN)
        return str(pid) in (r.stdout or "")
    except Exception:
        return False


def read_pid(path: Path):
    try:
        return int(path.read_text("utf-8").strip())
    except Exception:
        return None


def kill(pid: int):
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                       timeout=8, creationflags=NO_WIN)
    except Exception:
        pass


def start():
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        pw = Path(exe).with_name("pythonw.exe")
        if pw.exists():
            exe = str(pw)
    subprocess.Popen([exe, str(DOLL)], cwd=str(HERE), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)


def main():
    pid = read_pid(PIDF)
    if pid and alive(pid):
        kill(pid)
        PIDF.unlink(missing_ok=True)
        spid = read_pid(SERVER_PIDF)
        if spid and alive(spid):
            kill(spid)
        SERVER_PIDF.unlink(missing_ok=True)
    else:
        PIDF.unlink(missing_ok=True)
        start()


if __name__ == "__main__":
    main()

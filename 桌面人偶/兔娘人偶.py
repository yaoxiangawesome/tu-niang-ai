# -*- coding: utf-8 -*-
"""兔娘 · 桌面人偶
透明置顶的小人，会眨眼、会呼吸、会被戳、会说话。
依赖：PySide6（已装）
"""

import json
import math
import os
import random
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal, QObject
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QTextBrowser, QVBoxLayout, QWidget)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAS_AUDIO = True
except Exception:
    HAS_AUDIO = False

ROOT = Path(__file__).parent
APP = ROOT.parent                      # 兔娘AI 主目录
SPRITES = ROOT / "sprites"
STATE = ROOT / "doll_state.json"
PIDF = ROOT / "doll.pid"
PORTS = range(7860, 7870)

CANNED = [
    "在呢，我一直在这儿。",
    "累了就歇会儿嘛，莫硬撑。",
    "你今天吃饭没得哦。",
    "戳啥子戳，痒得很。",
    "嗯？喊我做啥子。",
    "我刚刚还想起你。",
    "喝口水，乖。",
    "慢慢来，急不倒。",
]

SPRITE_W = 200


# ---------------------------------------------------------------- 网络
def find_base(timeout=0.6):
    for p in PORTS:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/bootstrap", timeout=timeout) as r:
                if r.status == 200:
                    return f"http://127.0.0.1:{p}"
        except Exception:
            continue
    return None


def kill_py(pid):
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                       timeout=6, creationflags=0x08000000)
    except Exception:
        pass


def read_int(path):
    try:
        return int(Path(path).read_text("utf-8").strip())
    except Exception:
        return None


def ensure_server():
    base = find_base()
    if base:
        return base
    exe = sys.executable
    pyw = Path(exe).with_name("pythonw.exe")
    launcher = str(pyw) if pyw.exists() else exe
    try:
        log = open(ROOT / "server.log", "ab", buffering=0)
        globals()["_SERVER_LOG"] = log
        subprocess.Popen([launcher, str(APP / "server.py")], cwd=str(APP),
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         env=dict(os.environ, TUNIA_NO_BROWSER="1", PYTHONIOENCODING="utf-8"),
                         creationflags=0x08000000 if sys.platform == "win32" else 0)
    except Exception as e:
        try:
            (ROOT / "server.log").write_text(f"spawn failed: {e}", "utf-8")
        except Exception:
            pass
        return None
    for _ in range(18):
        time.sleep(0.5)
        base = find_base()
        if base:
            globals()["SPAWNED_SERVER"] = True
            return base
    return None


def http_json(url, payload=None, timeout=8):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_chat(base, text):
    """调 /api/chat 的 SSE，收完整段回复。"""
    body = json.dumps({"text": text, "mode": "chat"}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    acc, sentences = "", []
    with urllib.request.urlopen(req, timeout=90) as r:
        for raw in r:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except Exception:
                continue
            if ev.get("type") == "delta":
                acc += ev.get("text", "")
            elif ev.get("type") == "end":
                acc = ev.get("text", acc)
                sentences = ev.get("sentences") or [acc]
    return acc, sentences


class Net(QObject):
    """后台线程跑网络，结果回主线程。"""
    poke_done = Signal(str, list)
    chat_done = Signal(str, list)

    def __init__(self, doll):
        super().__init__()
        self.doll = doll
        self._lock = threading.Lock()

    def base(self):
        return self.doll.base

    def poke(self):
        def run():
            base = self.doll.base or ensure_server()
            self.doll.base = base
            if not base:
                text = random.choice(CANNED)
                self.poke_done.emit(text, [text])
                return
            try:
                d = http_json(base + "/api/poke", {})
                self.poke_done.emit(d["text"], d.get("sentences") or [d["text"]])
            except Exception:
                text = random.choice(CANNED)
                self.poke_done.emit(text, [text])

        threading.Thread(target=run, daemon=True).start()

    def chat(self, text):
        def run():
            base = self.doll.base or ensure_server()
            self.doll.base = base
            if not base:
                reply = "哦豁，我这边还没通上……你先把 启动.bat 开起哈。"
                self.chat_done.emit(reply, [reply])
                return
            try:
                reply, sents = http_chat(base, text)
            except Exception as e:
                reply = "哦豁，我卡住了，你再说一遍嘛。"
                sents = [reply]
            self.chat_done.emit(reply, sents)

        threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- 气泡
class SpeechBubble(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(
            "color:#4a3138;font-size:13.5px;line-height:1.6;background:transparent;"
            "font-family:'Microsoft YaHei UI','PingFang SC';")
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def say(self, text, anchor_widget, ms=6500):
        self.label.setText(text)
        self.label.setFixedWidth(228)
        self.label.adjustSize()
        h = self.label.sizeHint().height()
        self.resize(228 + 24, h + 22 + 12)
        self.label.setGeometry(12, 10, 228, h)
        self._place(anchor_widget)
        self.show()
        self.raise_()
        self.timer.start(ms)

    def _place(self, anchor):
        scr = QApplication.primaryScreen().availableGeometry()
        g = anchor.frameGeometry()
        x = g.center().x() - self.width() // 2
        y = g.top() - self.height() + 6
        x = max(scr.left() + 6, min(x, scr.right() - self.width() - 6))
        if y < scr.top() + 6:
            y = g.bottom() - 8
        self.move(x, y)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRect(0, 0, self.width() - 1, self.height() - 13)
        path = QPainterPath()
        path.addRoundedRect(r.toRectF(), 14, 14)
        tail = QPainterPath()
        tail.moveTo(self.width() / 2 - 7, r.bottom() - 1)
        tail.lineTo(self.width() / 2 + 7, r.bottom() - 1)
        tail.lineTo(self.width() / 2, r.bottom() + 11)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QColor(255, 224, 233))
        p.setBrush(QColor(255, 253, 251, 252))
        p.drawPath(path)

    def mousePressEvent(self, e):
        self.hide()


# ---------------------------------------------------------------- 聊天面板
class ChatPanel(QWidget):
    def __init__(self, doll):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.doll = doll
        self.resize(330, 420)

        card = QWidget(self)
        card.setObjectName("card")
        card.setStyleSheet("""
            #card{background:#fffdfb;border:1px solid #f4e3ea;border-radius:18px}
            QTextBrowser{background:transparent;border:none;color:#4a3138;font-size:13px;}
            QLineEdit{background:#fff5f8;border:1px solid #ffe0e9;border-radius:14px;
                      padding:8px 12px;font-size:13px;color:#4a3138;}
            QLineEdit:focus{border-color:#ffb9cd;}
            QPushButton{background:#ff8fb1;border:none;border-radius:14px;color:#fff;
                        padding:8px 14px;font-size:12.5px;}
            QPushButton:hover{background:#ff7ea6;}
            QScrollBar:vertical{width:5px;background:transparent;}
            QScrollBar::handle:vertical{background:#f6dfe7;border-radius:3px;}
        """)
        card.setGeometry(0, 0, self.width(), self.height())

        v = QVBoxLayout(card)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(8)

        head = QLabel("兔娘 · 小声说话", card)
        head.setStyleSheet("color:#c2718b;font-size:11.5px;font-weight:600;")
        v.addWidget(head)

        self.view = QTextBrowser(card)
        self.view.setTextInteractionFlags(Qt.NoTextInteraction)
        v.addWidget(self.view, 1)

        row = QHBoxLayout()
        self.input = QLineEdit(card)
        self.input.setPlaceholderText("说点啥子嘛…")
        self.input.returnPressed.connect(self.send)
        row.addWidget(self.input, 1)
        btn = QPushButton("发", card)
        btn.clicked.connect(self.send)
        row.addWidget(btn)
        v.addLayout(row)

        self.setWindowOpacity(0.98)
        self._bubble_count = 0

    def append(self, who, text):
        color = "#c2718b" if who == "me" else "#4a3138"
        align = "right" if who == "me" else "left"
        self.view.append(
            f'<div style="margin:6px 0;text-align:{align};color:{color};">'
            f'{text.replace(chr(10), "<br>")}</div>')
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def send(self):
        t = self.input.text().strip()
        if not t:
            return
        self.input.clear()
        self.append("me", t)
        self.doll.net.chat(t)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)

    def show_near(self, anchor):
        scr = QApplication.primaryScreen().availableGeometry()
        g = anchor.frameGeometry()
        x = g.center().x() - self.width() // 2
        y = g.top() - self.height() - 10
        x = max(scr.left() + 8, min(x, scr.right() - self.width() - 8))
        if y < scr.top() + 8:
            y = g.bottom() + 6
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()


# ---------------------------------------------------------------- 人偶
class Doll(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setWindowTitle("兔娘")
        try:
            PIDF.write_text(str(os.getpid()), "utf-8")
        except Exception:
            pass
        self.base = None
        self.voice_on = True
        self.spawned_server = False
        self.blinking = False
        self.phase = 0.0
        self.speaking_until = 0
        self.dragging = False
        self._press = None
        self._orig = None

        # 素材
        self.pm_base = self._load("base.png")
        self.pm_blink = self._load("blink.png")
        self.pm_shadow = self._load("shadow.png")
        w = SPRITE_W
        h = int(self.pm_base.height() * w / self.pm_base.width())
        self.pm_base = self.pm_base.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.pm_blink = self.pm_blink.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.pm_shadow = self.pm_shadow.scaled(132, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.resize(w + 12, h + 16)

        # 位置
        st = {}
        if STATE.exists():
            try:
                st = json.loads(STATE.read_text("utf-8"))
            except Exception:
                st = {}
        self.voice_on = st.get("voice", True)
        scr = QApplication.primaryScreen().availableGeometry()
        if "x" in st and "y" in st:
            x, y = int(st["x"]), int(st["y"])
            x = max(scr.left(), min(x, scr.right() - self.width()))
            y = max(scr.top(), min(y, scr.bottom() - self.height()))
        else:
            x = scr.right() - self.width() - 40
            y = scr.bottom() - self.height() - 20
        self.move(x, y)

        # 计时器
        self.anim = QTimer(self)
        self.anim.timeout.connect(self._tick)
        self.anim.start(40)
        self.blink_timer = QTimer(self)
        self.blink_timer.setSingleShot(True)
        self.blink_timer.timeout.connect(self._blink)
        self._schedule_blink()

        # 网络 / 音频
        self.net = Net(self)
        self.net.poke_done.connect(self._on_poke)
        self.net.chat_done.connect(self._on_chat)
        self.bubble = SpeechBubble()
        self.panel = ChatPanel(self)

        self.player = None
        self.audio = None
        self.queue = []
        if HAS_AUDIO:
            self.player = QMediaPlayer(self)
            self.audio = QAudioOutput(self)
            self.audio.setVolume(0.85)
            self.player.setAudioOutput(self.audio)
            self.player.playbackStateChanged.connect(self._on_play_state)
            self.player.errorOccurred.connect(lambda *a: self._next_audio())

        # 后台连服务
        threading.Thread(target=self._boot_server, daemon=True).start()

    def _load(self, name):
        p = SPRITES / name
        return QPixmap(str(p)) if p.exists() else QPixmap()

    def _boot_server(self):
        self.base = ensure_server()
        if globals().get("SPAWNED_SERVER"):
            self.spawned_server = True

    # ---------- 动画 ----------
    def _schedule_blink(self):
        self.blink_timer.start(random.randint(2200, 5600))

    def _blink(self):
        self.blinking = True
        self.update()
        QTimer.singleShot(140, self._unblink)

    def _unblink(self):
        self.blinking = False
        self.update()
        self._schedule_blink()

    def _tick(self):
        speed = 0.09 if time.time() < self.speaking_until else 0.055
        self.phase += speed
        self.update()

    def _bob(self):
        amp = 3.0 if time.time() < self.speaking_until else 2.0
        return math.sin(self.phase) * amp

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        bob = self._bob()
        # 影子
        sx = (self.width() - self.pm_shadow.width()) // 2
        sy = self.height() - self.pm_shadow.height() + 4
        p.setOpacity(0.55 - abs(bob) / 20)
        p.drawPixmap(sx, int(sy), self.pm_shadow)
        p.setOpacity(1.0)

        # 本体
        pm = self.pm_blink if self.blinking else self.pm_base
        px = (self.width() - pm.width()) // 2
        py = self.height() - pm.height() - 10 + bob
        p.drawPixmap(px, int(py), pm)

    # ---------- 交互 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self._menu(e.globalPosition().toPoint())
            return
        self.dragging = False
        self._press = e.globalPosition().toPoint()
        self._orig = self.pos()

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        d = e.globalPosition().toPoint() - self._press
        if abs(d.x()) > 4 or abs(d.y()) > 4:
            self.dragging = True
        if self.dragging:
            scr = QApplication.primaryScreen().availableGeometry()
            nx = self._orig.x() + d.x()
            ny = self._orig.y() + d.y()
            nx = max(scr.left() - 20, min(nx, scr.right() - self.width() + 20))
            ny = max(scr.top() - 10, min(ny, scr.bottom() - self.height() + 10))
            self.move(nx, ny)

    def mouseReleaseEvent(self, e):
        was = self.dragging
        self._press = None
        self.dragging = False
        if not was:
            self.poke()
        self._save()

    def mouseDoubleClickEvent(self, e):
        self.open_web()

    def poke(self):
        if time.time() - getattr(self, "_last_poke", 0) < 0.8:
            return
        self._last_poke = time.time()
        self.net.poke()

    def _on_poke(self, text, sentences):
        self.say(text, sentences)

    def _on_chat(self, text, sentences):
        self.panel.append("her", text)
        self.say(text, sentences, ms=9000)

    def say(self, text, sentences=None, ms=6500):
        self.bubble.say(text, self, ms)
        self.speaking_until = time.time() + 2.6
        if self.voice_on and HAS_AUDIO and sentences:
            self.queue.extend(sentences)
            if self.player.playbackState() != QMediaPlayer.PlayingState:
                self._next_audio()

    # ---------- 语音 ----------
    def _next_audio(self):
        if not self.queue or not HAS_AUDIO:
            return
        base = self.base or find_base()
        if not base:
            return
        s = self.queue.pop(0)
        url = base + "/api/tts?text=" + urllib.parse.quote(s)
        self.player.setSource(QUrl(url))
        self.player.play()
        self.speaking_until = time.time() + 2.2

    def _on_play_state(self, state):
        if state == QMediaPlayer.StoppedState and self.queue:
            QTimer.singleShot(200, self._next_audio)

    # ---------- 菜单 ----------
    def _menu(self, gpos):
        m = QMenu()
        m.setStyleSheet("""
            QMenu{background:#fffdfb;border:1px solid #f4e3ea;border-radius:10px;padding:5px;
                   font-family:'Microsoft YaHei UI';font-size:12.5px;color:#4a3138;}
            QMenu::item{padding:7px 18px;border-radius:7px;}
            QMenu::item:selected{background:#ffe9f0;color:#c2718b;}
            QMenu::separator{height:1px;background:#f4e3ea;margin:4px 8px;}
        """)
        m.addAction("跟她说句话…", self.open_panel)
        m.addAction("让她说一句", self.poke)
        m.addSeparator()
        a = QAction("声音", m)
        a.setCheckable(True)
        a.setChecked(self.voice_on)
        a.triggered.connect(self._toggle_voice)
        m.addAction(a)
        m.addAction("打开完整聊天页", self.open_web)
        m.addAction("回到右下角", self.to_corner)
        m.addSeparator()
        m.addAction("退出", self._quit)
        m.exec(gpos)

    def _toggle_voice(self, checked):
        self.voice_on = checked
        if not checked and HAS_AUDIO:
            self.queue.clear()
            self.player.stop()
        self._save()

    def open_panel(self):
        self.panel.show_near(self)

    def open_web(self):
        base = self.base or find_base()
        if base:
            import webbrowser
            webbrowser.open(base)
            return
        threading.Thread(target=lambda: (ensure_server(), None), daemon=True).start()
        self.bubble.say("我先把页面开起，等两秒哈。", self)

    def to_corner(self):
        scr = QApplication.primaryScreen().availableGeometry()
        self.move(scr.right() - self.width() - 40, scr.bottom() - self.height() - 20)
        self._save()

    def _quit(self):
        self._save()
        try:
            PIDF.unlink(missing_ok=True)
        except Exception:
            pass
        if self.spawned_server:
            spid = read_int(APP / "server.pid")
            if spid:
                kill_py(spid)
            try:
                (APP / "server.pid").unlink(missing_ok=True)
            except Exception:
                pass
        self.bubble.hide()
        self.panel.close()
        QApplication.quit()

    def _save(self):
        try:
            STATE.write_text(json.dumps(
                {"x": self.x(), "y": self.y(), "voice": self.voice_on}, ensure_ascii=False), "utf-8")
        except Exception:
            pass

    def closeEvent(self, e):
        self._save()
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("兔娘人偶")
    app.setQuitOnLastWindowClosed(False)
    font = QFont("Microsoft YaHei UI")
    font.setPointSize(9)
    app.setFont(font)
    d = Doll()
    d.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

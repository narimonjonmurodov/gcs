#!/usr/bin/env python3
"""
GCS: Human Detection - standalone app (FIXED receiver; UI and data format unchanged).
See the DatalinkReceiver docstring below for the list of bugs fixed.
"""

import hashlib
import json
import os
import re
import socket
import struct
import sys
import threading
import time
from datetime import datetime

from PyQt5.QtCore import QObject, pyqtSignal

import webbrowser
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal, QRectF, QFileSystemWatcher, QTimer
from PyQt5.QtGui import QPixmap, QPainter, QColor, QFont, QCursor
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QLabel, QPushButton, QGraphicsView,
    QGraphicsScene, QGraphicsPixmapItem, QFrame, QSplitter, QCheckBox,
    QComboBox
)

BASE_DATA_DIR = Path(os.path.expanduser("~")) / "Documents" / "GCS_MNM_Data"
os.makedirs(BASE_DATA_DIR, exist_ok=True)

# ----------------------------------------------------------------------------
# Receiver fixes:
#
#Detection datalink receiver (TCP 5055) - FIXED version of GroundControlStation.ReceiverThread.
#
#Wire protocol is 100 % unchanged (air_transmitter.py does not need to know):
#    [4B big-endian header len][header JSON][JPG][TXT]  ->  "ACK:<id>:OK\n" / "ACK:<id>:ERR_HASH\n"
#Files are still written to Documents/GCS_MNM_Data/session_YYYY-mm-dd_HH-MM-SS/<id>.jpg|.txt
#
#Bugs fixed:
# 1. STUCK RECEIVER (the "GCS receives nothing" bug). The old code served one connection
#    at a time and blocked forever in recv() with no timeout. When the datalink died
#    without a clean close (HM30 drop, Jetson reboot, transmitter restart) it never
#    noticed, so every new connection from the Jetson waited in the listen backlog and
#    never got an ACK. Now: every connection has its own thread, the NEWEST connection
#    replaces the old one, TCP keepalive detects dead links, and a frame that stops
#    half-way is dropped after FRAME_TIMEOUT_S.
# 2. A retransmitted pair (ACK lost on the radio link) used to be treated as an ID
#    conflict and opened a brand-new session folder. Now identical content is simply
#    acknowledged again; only DIFFERENT content with the same id opens a new session.
# 3. File names from the network were used as paths unchecked (path traversal).
#    Header sizes are now validated too (garbage could allocate gigabytes).
# 4. The QThread never stopped -> "QThread destroyed while running" crash on exit.
#    stop() now closes sockets and joins the threads.
# 5. On Windows SO_REUSEADDR lets two programs bind 5055 at once (one silently gets
#    nothing). SO_EXCLUSIVEADDRUSE is used there; a busy port is reported clearly.
# ----------------------------------------------------------------------------

LISTEN_IP = "0.0.0.0"
LISTEN_PORT = 5055
FRAME_TIMEOUT_S = 30.0          # max time for one started frame to finish arriving
MAX_HEADER = 64 * 1024
MAX_JPG = 64 * 1024 * 1024
MAX_TXT = 1024 * 1024
SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-]{1,64}\.(jpg|txt)$")


def get_timestamp_session_name():
    return f"session_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}"


def parse_txt_content(raw_text):
    info = {
        "image_id": "N/A", "timestamp": "N/A", "latitude": "N/A", "longitude": "N/A",
        "altitude_msl_m": "N/A", "altitude_rel_m": "N/A", "heading_deg": "N/A",
        "confidence": "N/A", "gps_status": "N/A", "raw_text": raw_text,
    }
    for line in raw_text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            val = v.strip()
            if val:
                info[k.strip().lower()] = val
    return info


def parse_txt_file(txt_path):
    if not os.path.exists(txt_path):
        info = parse_txt_content("")
        info["raw_text"] = "No GPS data (.txt) file found for this image."
        return info
    try:
        with open(txt_path, "r", encoding="utf-8", errors="replace") as f:
            return parse_txt_content(f.read())
    except Exception as e:
        info = parse_txt_content("")
        info["raw_text"] = f"Error reading file: {e}"
        return info


def _sha256_of_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _enable_keepalive(sock):
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    if sys.platform.startswith("win") and hasattr(socket, "SIO_KEEPALIVE_VALS"):
        try:
            sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 5000, 2000))  # on, idle 5 s, interval 2 s
        except OSError:
            pass
    else:
        for opt, val in (("TCP_KEEPIDLE", 5), ("TCP_KEEPINTVL", 2), ("TCP_KEEPCNT", 3)):
            if hasattr(socket, opt):
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), val)
                except OSError:
                    pass


class _Stopped(Exception):
    pass


class DatalinkReceiver(QObject):
    # (session_name, seq_id, jpg_path, txt_path, parsed_info)
    capture_ready = pyqtSignal(str, str, str, str, dict)
    # state: "listening" | "linked" | "error" ; text: human readable
    status_changed = pyqtSignal(str, str)
    log = pyqtSignal(str)

    def __init__(self, base_dir, port=LISTEN_PORT, parent=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.port = port
        self.current_session_name = None
        self.current_run_session = None
        self.received_count = 0
        self.last_rx_time = None
        self._stop = threading.Event()
        self._server = None
        self._accept_thread = None
        self._conn_lock = threading.Lock()
        self._active_conn = None
        self._handlers = []
        self._write_lock = threading.Lock()
        os.makedirs(self.base_dir, exist_ok=True)

    # ------------------------------------------------------------------ control
    def start(self):
        if self._accept_thread and self._accept_thread.is_alive():
            return
        self._stop.clear()
        self._accept_thread = threading.Thread(target=self._accept_loop, name="GCS-Accept", daemon=True)
        self._accept_thread.start()

    def stop(self):
        self._stop.set()
        srv = self._server
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        with self._conn_lock:
            conn = self._active_conn
        if conn is not None:
            self._kill(conn)
        if self._accept_thread:
            self._accept_thread.join(timeout=2.0)
        for t in list(self._handlers):
            t.join(timeout=2.0)

    def is_running(self):
        return bool(self._accept_thread and self._accept_thread.is_alive())

    # ------------------------------------------------------------------ internals
    def _emit_status(self, state, text):
        try:
            self.status_changed.emit(state, text)
        except RuntimeError:
            pass

    def _emit_log(self, text):
        try:
            self.log.emit(f"{datetime.now().strftime('%H:%M:%S')}  {text}")
        except RuntimeError:
            pass

    @staticmethod
    def _kill(conn):
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    def _open_server(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform.startswith("win") and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((LISTEN_IP, self.port))
        srv.listen(5)
        srv.settimeout(0.5)
        return srv

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                self._server = self._open_server()
            except OSError as e:
                busy = getattr(e, "errno", None) in (98, 10048, 48)
                msg = (f"PORT {self.port} IN USE - close the other GCS program" if busy
                       else f"NETWORK ERROR ({e}) - retrying")
                self._emit_status("error", msg)
                self._stop.wait(2.0)
                continue

            self._emit_status("listening", f"LISTENING ON PORT {self.port}")
            self._emit_log(f"Listening on TCP {self.port}")
            try:
                while not self._stop.is_set():
                    try:
                        conn, addr = self._server.accept()
                    except socket.timeout:
                        continue
                    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
                    _enable_keepalive(conn)
                    conn.settimeout(1.0)

                    # Newest connection wins: the Jetson only reconnects when its old link is dead.
                    with self._conn_lock:
                        old = self._active_conn
                        self._active_conn = conn
                    if old is not None:
                        self._emit_log("New air-unit connection - closing the previous (dead) one")
                        self._kill(old)

                    t = threading.Thread(target=self._handle_conn, args=(conn, addr),
                                         name=f"GCS-Conn-{addr[0]}", daemon=True)
                    self._handlers = [h for h in self._handlers if h.is_alive()] + [t]
                    t.start()
            except OSError as e:
                if not self._stop.is_set():
                    self._emit_status("error", f"NETWORK ADAPTER ERROR ({e}) - retrying")
                    self._stop.wait(1.0)
            finally:
                try:
                    self._server.close()
                except OSError:
                    pass
                self._server = None

    def _recv_exact(self, conn, n, idle_ok):
        """Read exactly n bytes. While idle_ok and nothing read yet, waiting is unlimited
        (the link may be quiet for minutes between detections); once a frame started,
        it must complete within FRAME_TIMEOUT_S."""
        buf = bytearray()
        started = None if idle_ok else time.monotonic()
        while len(buf) < n:
            if self._stop.is_set():
                raise _Stopped()
            try:
                chunk = conn.recv(min(65536, n - len(buf)))
            except socket.timeout:
                if started is not None and time.monotonic() - started > FRAME_TIMEOUT_S:
                    raise TimeoutError("frame transfer stalled")
                continue
            if not chunk:
                return None
            if started is None:
                started = time.monotonic()
            buf.extend(chunk)
        return bytes(buf)

    def _handle_conn(self, conn, addr):
        peer = addr[0]
        self._emit_status("linked", f"AIR UNIT LINKED ({peer})")
        self._emit_log(f"Air unit connected from {peer}")
        reason = "closed by air unit"
        try:
            while not self._stop.is_set():
                raw_len = self._recv_exact(conn, 4, idle_ok=True)
                if not raw_len:
                    break
                header_len = struct.unpack("!I", raw_len)[0]
                if not 0 < header_len <= MAX_HEADER:
                    raise ValueError(f"bad header length {header_len}")
                header_bytes = self._recv_exact(conn, header_len, idle_ok=False)
                if not header_bytes:
                    break
                header = json.loads(header_bytes.decode("utf-8"))

                seq_id = str(header["id"])
                jpg_size, txt_size = int(header["jpg_size"]), int(header["txt_size"])
                if not (0 <= jpg_size <= MAX_JPG and 0 <= txt_size <= MAX_TXT):
                    raise ValueError(f"bad payload sizes jpg={jpg_size} txt={txt_size}")

                jpg_bytes = self._recv_exact(conn, jpg_size, idle_ok=False)
                if jpg_bytes is None:
                    break
                txt_bytes = self._recv_exact(conn, txt_size, idle_ok=False)
                if txt_bytes is None:
                    break

                jpg_sha = hashlib.sha256(jpg_bytes).hexdigest()
                txt_sha = hashlib.sha256(txt_bytes).hexdigest()
                if jpg_sha != header["jpg_sha256"] or txt_sha != header["txt_sha256"]:
                    conn.sendall(f"ACK:{seq_id}:ERR_HASH\n".encode("utf-8"))
                    self._emit_log(f"#{seq_id} checksum mismatch - asked air unit to resend")
                    continue

                jpg_name = str(header["jpg_name"])
                txt_name = str(header["txt_name"])
                if not (SAFE_NAME.match(jpg_name) and SAFE_NAME.match(txt_name)):
                    raise ValueError(f"unsafe file names {header['jpg_name']!r} / {header['txt_name']!r}")

                result = self._store(seq_id, jpg_name, txt_name, jpg_bytes, txt_bytes, jpg_sha, txt_sha)
                # ACK only after the files are safely on disk (same rule as before).
                conn.sendall(f"ACK:{seq_id}:OK\n".encode("utf-8"))

                if result is None:
                    self._emit_log(f"#{seq_id} duplicate (re-sent after lost ACK) - acknowledged again")
                    continue
                session_name, final_jpg, final_txt = result
                self.received_count += 1
                self.last_rx_time = datetime.now()
                parsed = parse_txt_content(txt_bytes.decode("utf-8", errors="replace"))
                self._emit_log(f"#{seq_id} received ({len(jpg_bytes) // 1024} KB, "
                               f"GPS {parsed.get('gps_status', 'N/A')})")
                try:
                    self.capture_ready.emit(session_name, seq_id, final_jpg, final_txt, parsed)
                except RuntimeError:
                    pass
        except _Stopped:
            reason = "receiver stopped"
        except Exception as e:  # noqa: BLE001
            reason = f"{type(e).__name__}: {e}"
        finally:
            self._kill(conn)
            with self._conn_lock:
                still_active = self._active_conn is conn
                if still_active:
                    self._active_conn = None
            if not still_active:
                reason = "replaced by a newer connection"
            if not self._stop.is_set():
                self._emit_log(f"Air unit link ended ({reason})")
                if still_active:
                    self._emit_status("listening", f"LISTENING ON PORT {self.port} (link lost)")

    def _store(self, seq_id, jpg_name, txt_name, jpg_bytes, txt_bytes, jpg_sha, txt_sha):
        """Write the pair atomically. Returns (session, jpg, txt) or None for a duplicate."""
        with self._write_lock:
            if self.current_run_session is not None:
                cj = os.path.join(self.current_run_session, jpg_name)
                ct = os.path.join(self.current_run_session, txt_name)
                if os.path.exists(cj) or os.path.exists(ct):
                    try:
                        same = (os.path.exists(cj) and os.path.exists(ct)
                                and _sha256_of_file(cj) == jpg_sha and _sha256_of_file(ct) == txt_sha)
                    except OSError:
                        same = False
                    if same:
                        return None
                    self.current_run_session = None  # real id conflict -> new session

            if self.current_run_session is None:
                self.current_session_name = get_timestamp_session_name()
                self.current_run_session = os.path.join(self.base_dir, self.current_session_name)
                os.makedirs(self.current_run_session, exist_ok=True)

            final_jpg = os.path.join(self.current_run_session, jpg_name)
            final_txt = os.path.join(self.current_run_session, txt_name)
            for final, data in ((final_jpg, jpg_bytes), (final_txt, txt_bytes)):
                tmp = final + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                    f.flush()
                os.replace(tmp, final)
            return self.current_session_name, final_jpg, final_txt


class ZoomableImageViewer(QGraphicsView):
    zoom_changed = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#0d1117"))
        self.setFrameShape(QFrame.NoFrame)
        self._current_zoom = 1.0

    def set_image(self, jpg_path):
        if not jpg_path or not os.path.exists(jpg_path):
            self._pixmap_item.setPixmap(QPixmap())
            return

        pixmap = QPixmap(jpg_path)
        if not pixmap.isNull():
            self._pixmap_item.setPixmap(pixmap)
            self._scene.setSceneRect(QRectF(pixmap.rect()))
            self.fit_to_window()

    def fit_to_window(self):
        if not self._pixmap_item.pixmap().isNull():
            self.resetTransform()
            self.fitInView(self._pixmap_item, Qt.KeepAspectRatio)
            self._current_zoom = 1.0
            self.zoom_changed.emit(self._current_zoom)

    def scale_by(self, factor):
        if not self._pixmap_item.pixmap().isNull():
            new_zoom = self._current_zoom * factor
            if 0.5 <= new_zoom <= 20.0:
                self.scale(factor, factor)
                self._current_zoom = new_zoom
                self.zoom_changed.emit(self._current_zoom)

    def wheelEvent(self, event):
        self.scale_by(1.25 if event.angleDelta().y() > 0 else 0.8)

    def mouseDoubleClickEvent(self, event):
        self.fit_to_window()
        super().mouseDoubleClickEvent(event)


class TacticalGCSWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GCS: Human Detection app Provided by MNM")
        self.resize(1400, 860)
        self.captures = {}
        self.current_coords = None
        self.active_session_dir = None

        self._apply_dark_theme()
        self._build_ui()

        # Debounced File Watcher strictly for manual drag-and-drop folder edits
        self._sync_timer = QTimer()
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._sync_folder_state)
        self.watcher = QFileSystemWatcher()

        self._populate_sessions_dropdown()

        # Zero-latency Datalink Engine
        self.receiver = DatalinkReceiver(str(BASE_DATA_DIR), LISTEN_PORT)
        self.receiver.capture_ready.connect(self.on_live_capture_received)
        self.receiver.status_changed.connect(self.on_status_changed)
        self.receiver.start()

        if self.active_session_dir:
            self._sync_folder_state()

    def _apply_dark_theme(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background-color: #0f141c; color: #e6edf3; font-family: 'Segoe UI', 'Ubuntu', sans-serif; }
            QComboBox {
                background-color: #161b22; border: 1px solid #30363d; border-radius: 6px;
                padding: 5px 12px; color: #58a6ff; font-weight: bold; font-size: 13px;
            }
            QComboBox::drop-down { border: none; }
            QComboBox QAbstractItemView {
                background-color: #161b22; selection-background-color: #1f6feb;
                selection-color: #ffffff; color: #e6edf3; border: 1px solid #30363d;
            }
            QListWidget { background-color: #161b22; border: 1px solid #30363d; border-radius: 6px; padding: 4px; font-size: 13px; outline: none; }
            QListWidget::item { padding: 12px; border-bottom: 1px solid #21262d; border-radius: 4px; }
            QListWidget::item:selected { background-color: #1f6feb; color: #ffffff; font-weight: bold; }
            QPushButton { background-color: #21262d; border: 1px solid #30363d; border-radius: 6px; padding: 8px 14px; color: #e6edf3; font-weight: 600; }
            QPushButton:hover { background-color: #30363d; border-color: #8b949e; }
            QPushButton#MapButton { background-color: #238636; border: 1px solid #2ea043; color: #ffffff; font-size: 14px; padding: 12px; font-weight: bold; }
            QPushButton#MapButton:hover { background-color: #2ea043; }
            QPushButton#MapButton:disabled { background-color: #21262d; border: 1px solid #30363d; color: #8b949e; }
            QPushButton#CoordsLink { text-align: left; background-color: #0d1117; border: 1px solid #1f6feb; color: #58a6ff; font-family: monospace; font-size: 14px; padding: 10px; }
            QPushButton#CoordsLink:disabled { border: 1px solid #30363d; color: #8b949e; }
            QFrame#Card { background-color: #161b22; border: 1px solid #30363d; border-radius: 8px; }
        """)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        header = QFrame()
        header.setObjectName("Card")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 10, 16, 10)

        title_lbl = QLabel("GCS: Human Detection")
        title_lbl.setFont(QFont("Segoe UI", 13, QFont.Bold))
        title_lbl.setStyleSheet("color: #58a6ff;")

        session_lbl = QLabel("SESSION:")
        session_lbl.setStyleSheet("font-weight: bold; color: #8b949e; margin-left: 20px;")

        self.session_selector = QComboBox()
        self.session_selector.currentIndexChanged.connect(self.on_session_changed)

        self.auto_select_cb = QCheckBox("Auto-Display Latest")
        self.auto_select_cb.setChecked(True)

        self.link_badge = QLabel("INITIALIZING...")
        self.link_badge.setStyleSheet("background-color: #1f2937; color: #3fb950; padding: 5px 12px; border-radius: 4px; font-weight: bold;")

        header_layout.addWidget(title_lbl)
        header_layout.addWidget(session_lbl)
        header_layout.addWidget(self.session_selector)
        header_layout.addStretch()
        header_layout.addWidget(self.auto_select_cb)
        header_layout.addSpacing(15)
        header_layout.addWidget(self.link_badge)
        main_layout.addWidget(header)

        splitter = QSplitter(Qt.Horizontal)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        feed_title = QLabel("DETECTION LOG")
        feed_title.setStyleSheet("font-weight: bold; color: #8b949e;")
        self.capture_list = QListWidget()
        self.capture_list.currentItemChanged.connect(self.on_item_selected)
        left_layout.addWidget(feed_title)
        left_layout.addWidget(self.capture_list)

        center_card = QFrame()
        center_card.setObjectName("Card")
        center_layout = QVBoxLayout(center_card)
        center_layout.setContentsMargins(8, 8, 8, 8)

        self.viewer = ZoomableImageViewer()
        toolbar = QHBoxLayout()
        btn_zoom_in = QPushButton("Zoom In (+)")
        btn_zoom_out = QPushButton("Zoom Out (-)")
        btn_fit = QPushButton("Reset / Fit (Double-Click)")
        self.zoom_label = QLabel("Zoom: 1.0x  |  Scroll Wheel to Zoom, Drag to Pan")
        self.zoom_label.setStyleSheet("color: #8b949e;")

        btn_zoom_in.clicked.connect(lambda: self.viewer.scale_by(1.3))
        btn_zoom_out.clicked.connect(lambda: self.viewer.scale_by(0.77))
        btn_fit.clicked.connect(self.viewer.fit_to_window)
        self.viewer.zoom_changed.connect(lambda z: self.zoom_label.setText(f"Zoom: {z:.1f}x  |  Scroll Wheel to Zoom, Drag to Pan"))

        toolbar.addWidget(btn_zoom_in)
        toolbar.addWidget(btn_zoom_out)
        toolbar.addWidget(btn_fit)
        toolbar.addStretch()
        toolbar.addWidget(self.zoom_label)

        center_layout.addLayout(toolbar)
        center_layout.addWidget(self.viewer)

        right_card = QFrame()
        right_card.setObjectName("Card")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(16, 16, 16, 16)
        right_layout.setSpacing(12)

        gps_header = QLabel("AIRCRAFT GPS TELEMETRY (.TXT)")
        gps_header.setStyleSheet("font-weight: bold; color: #58a6ff; font-size: 13px;")
        right_layout.addWidget(gps_header)

        self.lbl_id = QLabel("Capture ID: --")
        self.lbl_time = QLabel("Timestamp: --")
        self.lbl_conf = QLabel("AI Confidence: --")
        self.lbl_alt = QLabel("Aircraft Altitude: --")
        self.lbl_hdg = QLabel("Aircraft Heading: --")

        for lbl in [self.lbl_id, self.lbl_time, self.lbl_conf, self.lbl_alt, self.lbl_hdg]:
            lbl.setStyleSheet("font-size: 13px; padding: 3px 0;")
            lbl.setWordWrap(True)
            right_layout.addWidget(lbl)

        coord_title = QLabel("CLICKABLE GPS COORDINATES:")
        coord_title.setStyleSheet("font-weight: bold; color: #8b949e; margin-top: 8px;")
        right_layout.addWidget(coord_title)

        self.btn_coords_link = QPushButton("NO DATA LOADED")
        self.btn_coords_link.setObjectName("CoordsLink")
        self.btn_coords_link.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_coords_link.clicked.connect(self.open_in_google_maps)
        self.btn_coords_link.setEnabled(False)
        right_layout.addWidget(self.btn_coords_link)

        self.btn_open_map = QPushButton("OPEN LOCATION IN GOOGLE MAPS")
        self.btn_open_map.setObjectName("MapButton")
        self.btn_open_map.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_open_map.clicked.connect(self.open_in_google_maps)
        self.btn_open_map.setEnabled(False)
        right_layout.addWidget(self.btn_open_map)

        raw_title = QLabel("RAW .TXT FILE CONTENT:")
        raw_title.setStyleSheet("font-weight: bold; color: #8b949e; margin-top: 10px;")
        right_layout.addWidget(raw_title)

        self.lbl_raw_txt = QLabel("")
        self.lbl_raw_txt.setStyleSheet("background-color: #0d1117; border: 1px solid #30363d; border-radius: 4px; padding: 10px; font-family: monospace; font-size: 12px; color: #c9d1d9;")
        self.lbl_raw_txt.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.lbl_raw_txt.setWordWrap(True)
        right_layout.addWidget(self.lbl_raw_txt, 1)

        splitter.addWidget(left_widget)
        splitter.addWidget(center_card)
        splitter.addWidget(right_card)
        splitter.setSizes([270, 760, 350])
        main_layout.addWidget(splitter, 1)

    def _update_watched_directory(self, folder_path):
        current_paths = self.watcher.directories()
        if current_paths:
            self.watcher.removePaths(current_paths)
        if folder_path and os.path.exists(folder_path):
            self.watcher.addPath(folder_path)
            try:
                self.watcher.directoryChanged.disconnect()
            except TypeError:
                pass
            self.watcher.directoryChanged.connect(self.trigger_sync)

    def _populate_sessions_dropdown(self):
        self.session_selector.blockSignals(True)
        self.session_selector.clear()

        os.makedirs(BASE_DATA_DIR, exist_ok=True)
        all_entries = os.listdir(BASE_DATA_DIR)
        sessions = [
            d for d in all_entries
            if os.path.isdir(os.path.join(BASE_DATA_DIR, d)) and d.startswith("session_")
        ]
        sessions.sort(reverse=True)

        for s in sessions:
            self.session_selector.addItem(s, os.path.join(BASE_DATA_DIR, s))

        if self.session_selector.count() > 0:
            self.session_selector.setCurrentIndex(0)
            self.active_session_dir = self.session_selector.currentData()
            self._update_watched_directory(self.active_session_dir)

        self.session_selector.blockSignals(False)

    def on_live_capture_received(self, session_name, seq_id, jpg_path, txt_path, parsed_info):
        """Instant zero-delay ingestion path for incoming datalink captures."""
        session_dir = os.path.join(BASE_DATA_DIR, session_name)

        # 1. If a new session was opened by ReceiverThread, switch dropdown immediately
        if self.session_selector.findText(session_name) == -1:
            self.session_selector.blockSignals(True)
            self.session_selector.insertItem(0, session_name, session_dir)
            self.session_selector.setCurrentIndex(0)
            self.session_selector.blockSignals(False)

            self.active_session_dir = session_dir
            self._update_watched_directory(session_dir)
            self.captures.clear()
            self.capture_list.clear()

        # Ignore UI insertion if operator is currently inspecting an older historical session
        if self.active_session_dir != session_dir:
            return

        # 2. Insert directly into list and render immediately without waiting for timers
        lat = parsed_info.get("latitude", "N/A")
        lon = parsed_info.get("longitude", "N/A")
        label_text = f"File: {seq_id} | GPS: {lat}, {lon}"

        self.captures[seq_id] = (jpg_path, txt_path)
        item = QListWidgetItem(label_text)
        item.setData(Qt.UserRole, seq_id)
        self.capture_list.addItem(item)

        if self.auto_select_cb.isChecked():
            self.capture_list.blockSignals(True)
            self.capture_list.setCurrentItem(item)
            self.capture_list.blockSignals(False)
            self._render_capture_details(seq_id, jpg_path, parsed_info)

    def on_session_changed(self, index):
        if index < 0:
            return
        selected_dir = self.session_selector.currentData()
        self.active_session_dir = selected_dir
        self._update_watched_directory(selected_dir)

        self.captures.clear()
        self.capture_list.clear()
        self.viewer.set_image("")
        self.lbl_id.setText("Capture ID: --")
        self.lbl_raw_txt.setText("")
        self.btn_coords_link.setText("NO DATA LOADED")
        self.btn_coords_link.setEnabled(False)
        self.btn_open_map.setEnabled(False)

        self._sync_folder_state()

    def trigger_sync(self):
        if self._sync_timer.isActive():
            self._sync_timer.stop()
        self._sync_timer.start(150)

    def _sync_folder_state(self):
        """Reconciles manual file drops/deletions in the active folder."""
        if not self.active_session_dir or not os.path.exists(self.active_session_dir):
            return

        current_files = set(os.listdir(self.active_session_dir))
        current_bases = {f[:-4] for f in current_files if f.lower().endswith(".jpg") and not f.endswith(".tmp")}

        items_to_remove = [seq_id for seq_id in self.captures.keys() if seq_id not in current_bases]
        for seq_id in items_to_remove:
            self.captures.pop(seq_id, None)
            for i in range(self.capture_list.count()):
                item = self.capture_list.item(i)
                if item and item.data(Qt.UserRole) == seq_id:
                    self.capture_list.takeItem(i)
                    break

        if self.capture_list.count() == 0:
            self.viewer.set_image("")
            self.lbl_id.setText("Capture ID: --")
            self.lbl_raw_txt.setText("")
            self.btn_coords_link.setText("NO DATA LOADED")
            self.btn_coords_link.setEnabled(False)
            self.btn_open_map.setEnabled(False)

        sorted_bases = list(current_bases)
        sorted_bases.sort(key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else str(x)))

        last_added_item = None

        for base_name in sorted_bases:
            seq_id_str = str(base_name)
            jpg_p = os.path.join(self.active_session_dir, f"{base_name}.jpg")
            txt_p = os.path.join(self.active_session_dir, f"{base_name}.txt")

            if seq_id_str not in self.captures:
                info = parse_txt_file(txt_path=txt_p)
                lat, lon = info.get("latitude", "N/A"), info.get("longitude", "N/A")
                label_text = f"File: {seq_id_str} | GPS: {lat}, {lon}"

                self.captures[seq_id_str] = (jpg_p, txt_p)
                item = QListWidgetItem(label_text)
                item.setData(Qt.UserRole, seq_id_str)
                self.capture_list.addItem(item)
                last_added_item = item

        if last_added_item and self.auto_select_cb.isChecked():
            self.capture_list.setCurrentItem(last_added_item)
        elif self.capture_list.count() > 0 and self.capture_list.currentItem() is None:
            self.capture_list.setCurrentItem(self.capture_list.item(0))

    def on_status_changed(self, state, status_text):
        color = {"linked": "#3fb950", "listening": "#58a6ff", "error": "#f85149"}.get(state, "#8b949e")
        self.link_badge.setText(status_text)
        self.link_badge.setStyleSheet(f"background-color: #1f2937; color: {color}; padding: 5px 12px; border-radius: 4px; font-weight: bold;")

    def closeEvent(self, event):
        # FIX: stop the receiver threads/sockets before Qt tears down (old code crashed on exit)
        self.receiver.stop()
        event.accept()

    def on_item_selected(self, current, previous):
        if not current:
            return
        seq_id = current.data(Qt.UserRole)
        if seq_id not in self.captures:
            return

        jpg_path, txt_path = self.captures[seq_id]
        info = parse_txt_file(txt_path)
        self._render_capture_details(seq_id, jpg_path, info)

    def _render_capture_details(self, seq_id, jpg_path, info):
        self.viewer.set_image(jpg_path)

        lat = info.get("latitude", "N/A")
        lon = info.get("longitude", "N/A")

        self.lbl_id.setText(f"Capture ID: {seq_id} ({os.path.basename(jpg_path)})")
        self.lbl_time.setText(f"Timestamp: {info.get('timestamp', 'N/A')}")

        conf_str = info.get('confidence', 'N/A')
        if conf_str != "N/A":
            try:
                self.lbl_conf.setText(f"AI Confidence: {float(conf_str) * 100:.1f}%")
            except ValueError:
                self.lbl_conf.setText(f"AI Confidence: {conf_str}")
        else:
            self.lbl_conf.setText("AI Confidence: N/A")

        self.lbl_alt.setText(f"Altitude: {info.get('altitude_rel_m', 'N/A')}m REL / {info.get('altitude_msl_m', 'N/A')}m MSL")
        self.lbl_hdg.setText(f"Heading: {info.get('heading_deg', 'N/A')}° ({info.get('gps_status', 'N/A')})")

        if lat == "N/A" or lon == "N/A":
            self.current_coords = None
            self.btn_coords_link.setText("NO GPS COORDINATES AVAILABLE")
            self.btn_coords_link.setEnabled(False)
            self.btn_open_map.setEnabled(False)
        else:
            self.current_coords = (lat, lon)
            self.btn_coords_link.setText(f"LAT: {lat}\nLON: {lon}  (Click to Map)")
            self.btn_coords_link.setEnabled(True)
            self.btn_open_map.setEnabled(True)

        self.lbl_raw_txt.setText(info.get("raw_text", "No Text Data Found."))

    def open_in_google_maps(self):
        if not self.current_coords:
            return
        lat, lon = self.current_coords
        webbrowser.open(f"https://www.google.com/maps?q={lat},{lon}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = TacticalGCSWindow()
    win.show()
    sys.exit(app.exec_())
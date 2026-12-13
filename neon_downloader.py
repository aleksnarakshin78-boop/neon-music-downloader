import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QProcess, QThread, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid
from yt_dlp import YoutubeDL


APP_DIR = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)

YTDLP_RELEASE_URL = (
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
)

BITRATE_CHOICES: list[tuple[str, str | None]] = [
    ("Оригинал", None),
    ("320 kbps", "320"),
    ("256 kbps", "256"),
    ("192 kbps", "192"),
    ("128 kbps", "128"),
]

THEME_QSS = """
QMainWindow, QWidget#rootWidget {
    background-color: #121212;
}
QLabel {
    color: #E0E0E0;
    font-family: 'Arial';
}
QLabel#appTitle {
    color: #FFFFFF;
    font-size: 24px;
    font-weight: bold;
}
QLabel#mutedText {
    color: #A0A0A0;
    font-size: 12px;
}
QToolButton#menuBtn {
    background-color: #1E1E1E;
    color: #FFFFFF;
    border: 1px solid #333333;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 18px;
    font-weight: bold;
}
QToolButton#menuBtn:hover:!disabled {
    background-color: #292132;
    border: 1px solid #7B2CBF;
}
QToolButton#menuBtn:disabled {
    background-color: #2A2A2A;
    color: #777777;
}
QToolButton#menuBtn::menu-indicator {
    image: none;
    width: 0px;
}
QMenu {
    background-color: #1E1E1E;
    color: #E0E0E0;
    border: 1px solid #333333;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item {
    padding: 8px 14px;
    border-radius: 6px;
}
QMenu::item:selected {
    background-color: #7B2CBF;
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: #777777;
}
QLineEdit, QComboBox {
    background-color: #1E1E1E;
    color: #FFFFFF;
    border: 2px solid #333333;
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
}
QLineEdit:focus, QComboBox:hover:!disabled {
    border: 2px solid #7B2CBF;
}
QLineEdit#dirField {
    color: #A0A0A0;
}
QLineEdit#dirField:focus {
    border: 2px solid #333333;
}
QComboBox {
    min-width: 130px;
}
QComboBox:disabled {
    background-color: #2A2A2A;
    color: #777777;
    border: 2px solid #333333;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #1E1E1E;
    color: #FFFFFF;
    border: 1px solid #333333;
    selection-background-color: #7B2CBF;
    selection-color: #FFFFFF;
    outline: none;
}
QPushButton {
    background-color: #7B2CBF;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 11px 18px;
    font-weight: bold;
    font-size: 14px;
}
QPushButton:hover:!disabled {
    background-color: #9D4EDD;
}
QPushButton:disabled {
    background-color: #444444;
    color: #888888;
}
QPushButton#stopBtn {
    background-color: #3A1F2D;
    color: #FF5555;
}
QPushButton#stopBtn:hover:!disabled {
    background-color: #51283B;
}
QPushButton#stopBtn:disabled {
    background-color: #444444;
    color: #888888;
}
QProgressBar {
    background-color: #1E1E1E;
    border: none;
    border-radius: 5px;
    height: 10px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #7B2CBF;
    border-radius: 5px;
}
QListWidget {
    background-color: #1E1E1E;
    border: 1px solid #2D2D2D;
    border-radius: 10px;
    padding: 8px;
    outline: none;
}
QListWidget::item {
    border-radius: 8px;
    padding: 6px;
}
QListWidget::item:hover {
    background-color: #292132;
}
QListWidget::item:selected {
    background-color: #38234A;
}
QLabel#coverFallback {
    background-color: #7B2CBF;
    color: #FFFFFF;
    border-radius: 10px;
    font-size: 20px;
    font-weight: bold;
}
QFrame#divider {
    background-color: #2D2D2D;
    max-height: 1px;
}
"""


class CancelledError(Exception):
    pass


class UpdateWorker(QThread):
    status_changed = Signal(str)
    completed = Signal(bool, str)

    def __init__(self, target_dir: Path, url: str = YTDLP_RELEASE_URL, parent=None) -> None:
        super().__init__(parent)
        self.target_dir = target_dir
        self.url = url
        self.exe_file = self.target_dir / "yt-dlp.exe"
        self.cache_file = self.target_dir / "yt-dlp.cache.json"

    def _read_cache(self) -> dict:
        if not self.cache_file.exists():
            return {}
        try:
            return json.loads(self.cache_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_cache(self, payload: dict) -> None:
        self.cache_file.write_text(json.dumps(payload), encoding="utf-8")

    def run(self) -> None:
        self.target_dir.mkdir(parents=True, exist_ok=True)
        cache = self._read_cache()
        headers = {"User-Agent": "NeonMusicDownloader"}

        if self.exe_file.exists():
            if cache.get("etag"):
                headers["If-None-Match"] = cache["etag"]
            elif cache.get("last_modified"):
                headers["If-Modified-Since"] = cache["last_modified"]

        try:
            self.status_changed.emit("Проверка обновления yt-dlp…")
            request = urllib.request.Request(self.url, headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status == 304:
                    self.completed.emit(True, "yt-dlp уже актуальной версии.")
                    return

                self.status_changed.emit("Скачивание обновления yt-dlp…")
                content = response.read()
                if len(content) < 1_000_000:
                    raise RuntimeError("Получен неполный файл обновления.")

                temp_file = self.exe_file.with_suffix(".download")
                temp_file.write_bytes(content)
                temp_file.replace(self.exe_file)

                self._write_cache(
                    {
                        "etag": response.headers.get("ETag", ""),
                        "last_modified": response.headers.get("Last-Modified", ""),
                    }
                )
                self.completed.emit(True, "yt-dlp обновлен")
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                self.completed.emit(True, "yt-dlp уже актуальной версии.")
            else:
                self.completed.emit(False, f"Ошибка загрузки ({exc.code}).")
        except Exception as exc:
            self.completed.emit(False, f"Не удалось обновить yt-dlp: {exc}")


class LibraryDownloadWorker(QThread):
    status_changed = Signal(str)
    percent_changed = Signal(int)
    track_ready = Signal(str, str, str)
    failed = Signal(str)

    def __init__(self, url: str, out_dir: Path, bitrate: str | None) -> None:
        super().__init__()
        self.url = url
        self.out_dir = out_dir
        self.bitrate = bitrate
        self._stop_requested = False

    def request_stop(self) -> None:
        self._stop_requested = True

    def _filter_hook(self, info_dict, *, incomplete):
        if self._stop_requested:
            raise CancelledError("Остановлено пользователем.")
        return None

    def _progress_hook(self, info: dict) -> None:
        if self._stop_requested:
            raise CancelledError("Остановлено пользователем.")

        state = info.get("status")
        if state == "downloading":
            done = info.get("downloaded_bytes") or 0
            total = info.get("total_bytes") or info.get("total_bytes_estimate") or 0
            pct = max(0, min(100, int(done * 100 / total))) if total > 0 else 0
            self.percent_changed.emit(pct)
            title = (info.get("info_dict") or {}).get("title")
            self.status_changed.emit(
                f"Загрузка: {title} — {pct}%" if title else f"Загрузка: {pct}%"
            )
        elif state == "finished":
            self.percent_changed.emit(100)
            self.status_changed.emit("Обработка аудио…")

    def run(self) -> None:
        try:
            opts = {
                "format": "bestaudio/best",
                "outtmpl": str(self.out_dir / "%(title)s [%(id)s].%(ext)s"),
                "noplaylist": False,
                "quiet": True,
                "no_warnings": True,
                "match_filter": self._filter_hook,
                "progress_hooks": [self._progress_hook],
            }
            if APP_DIR.exists():
                opts["ffmpeg_location"] = str(APP_DIR)
            if self.bitrate:
                opts["postprocessors"] = [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": self.bitrate,
                    }
                ]

            with YoutubeDL(opts) as ydl:
                meta = ydl.extract_info(self.url, download=True)

            if not meta:
                raise RuntimeError("Не удалось получить данные о треке.")

            items = meta.get("entries") or [meta]
            saved = 0
            for entry in items:
                if not entry:
                    continue
                req_downloads = entry.get("requested_downloads") or []
                req_path = (
                    req_downloads[0].get("filepath")
                    if req_downloads and req_downloads[0]
                    else None
                )
                filepath = (
                    req_path
                    or entry.get("_filename")
                    or ydl.prepare_filename(entry)
                )
                if self.bitrate:
                    mp3 = Path(filepath).with_suffix(".mp3")
                    if mp3.exists():
                        filepath = str(mp3)
                title = entry.get("title") or Path(filepath).stem
                thumb = entry.get("thumbnail") or ""
                self.track_ready.emit(title, filepath, thumb)
                saved += 1

            if saved == 0:
                raise RuntimeError("Треки для загрузки не найдены.")
        except CancelledError:
            return
        except Exception as exc:
            if not self._stop_requested:
                self.failed.emit(str(exc))


class NeonDownloaderWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Neon Music Downloader")
        self.resize(620, 560)
        self.setMinimumSize(480, 420)

        self.out_dir = Path.home() / "Music" / "YouTube Downloads"
        self.network = QNetworkAccessManager(self)

        self._update_worker: UpdateWorker | None = None
        self._lib_worker: LibraryDownloadWorker | None = None
        self._cli_process: QProcess | None = None
        self._cli_cancelled = False

        self._setup_ui()

    def _ytdlp_exe_path(self) -> Path:
        return self.out_dir / "bin" / "yt-dlp.exe"

    def _setup_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 26, 28, 24)
        layout.setSpacing(14)

        top_bar = QHBoxLayout()
        title_label = QLabel("Neon Music Downloader")
        title_label.setObjectName("appTitle")

        self.menu_button = QToolButton()
        self.menu_button.setText("☰")
        self.menu_button.setObjectName("menuBtn")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        menu = QMenu(self)
        self.update_action = QAction("Скачать обновления для yt-dlp", self)
        self.update_action.triggered.connect(self.run_ytdlp_update)
        menu.addAction(self.update_action)
        self.menu_button.setMenu(menu)

        top_bar.addWidget(title_label)
        top_bar.addStretch()
        top_bar.addWidget(self.menu_button)
        layout.addLayout(top_bar)

        subtitle = QLabel("Вставьте ссылку на YouTube-видео для загрузки аудио")
        subtitle.setObjectName("mutedText")
        layout.addWidget(subtitle)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self.url_input.returnPressed.connect(self.start_download)
        layout.addWidget(self.url_input)

        dir_row = QHBoxLayout()
        self.dir_input = QLineEdit()
        self.dir_input.setObjectName("dirField")
        self.dir_input.setReadOnly(True)
        self.dir_input.setText(str(self.out_dir))
        dir_row.addWidget(self.dir_input, 1)

        self.browse_button = QPushButton("Обзор…")
        self.browse_button.clicked.connect(self.pick_directory)
        dir_row.addWidget(self.browse_button)
        layout.addLayout(dir_row)

        controls_row = QHBoxLayout()
        self.bitrate_box = QComboBox()
        for label, kbps in BITRATE_CHOICES:
            self.bitrate_box.addItem(label, kbps)
        controls_row.addWidget(self.bitrate_box)

        self.start_button = QPushButton("Скачать")
        self.start_button.clicked.connect(self.start_download)
        controls_row.addWidget(self.start_button, 1)

        self.stop_button = QPushButton("Стоп")
        self.stop_button.setObjectName("stopBtn")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_download)
        controls_row.addWidget(self.stop_button)
        layout.addLayout(controls_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status_label = QLabel(
            "Файлы сохраняются в папку Music/YouTube Downloads"
        )
        self.status_label.setObjectName("mutedText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        line = QFrame()
        line.setObjectName("divider")
        line.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(line)

        list_title = QLabel("Загруженные треки")
        list_title.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(list_title)

        self.tracks_view = QListWidget()
        self.tracks_view.setSpacing(4)
        self.tracks_view.itemActivated.connect(self.open_track)
        layout.addWidget(self.tracks_view, 1)

    def _is_busy(self) -> bool:
        return bool(
            (self._update_worker and self._update_worker.isRunning())
            or (self._lib_worker and self._lib_worker.isRunning())
            or (self._cli_process and self._cli_process.state() != QProcess.ProcessState.NotRunning)
        )

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.menu_button.setEnabled(enabled)
        self.update_action.setEnabled(enabled)
        self.url_input.setEnabled(enabled)
        self.dir_input.setEnabled(enabled)
        self.browse_button.setEnabled(enabled)
        self.bitrate_box.setEnabled(enabled)
        self.start_button.setEnabled(enabled)

    def pick_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Выберите папку для сохранения",
            str(self.out_dir),
        )
        if chosen:
            self.out_dir = Path(chosen)
            self.dir_input.setText(chosen)
            self.status_label.setText("Папка сохранения изменена.")

    def run_ytdlp_update(self) -> None:
        if self._is_busy():
            self.status_label.setText("Дождитесь завершения текущей операции.")
            return

        self._set_controls_enabled(False)
        worker = UpdateWorker(self._ytdlp_exe_path().parent, parent=self)
        worker.status_changed.connect(self.status_label.setText)
        worker.completed.connect(self._on_update_done)
        worker.finished.connect(self._on_update_cleanup)
        self._update_worker = worker
        worker.start()

    def _on_update_done(self, ok: bool, message: str) -> None:
        self.status_label.setText(message)
        if not ok:
            QMessageBox.warning(self, "Обновление yt-dlp", message)

    def _on_update_cleanup(self) -> None:
        self._update_worker = None
        if not self._is_busy():
            self._set_controls_enabled(True)

    def start_download(self) -> None:
        if self._is_busy():
            return

        url = self.url_input.text().strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            self.status_label.setText(
                "Введите корректную ссылку, начинающуюся с http:// или https://."
            )
            return

        bitrate = self.bitrate_box.currentData()
        self.out_dir.mkdir(parents=True, exist_ok=True)

        self._set_controls_enabled(False)
        self.stop_button.setEnabled(True)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.status_label.setText("Подключение к YouTube…")

        exe_file = self._ytdlp_exe_path()
        if exe_file.exists():
            self._start_cli_download(url, exe_file, bitrate)
        else:
            self._start_lib_download(url, bitrate)

    def _start_cli_download(self, url: str, exe_file: Path, bitrate: str | None) -> None:
        args = [
            "-f",
            "bestaudio/best",
            "-o",
            str(self.out_dir / "%(title)s [%(id)s].%(ext)s"),
            "--no-warnings",
            "--newline",
            "--print",
            "after_move:%(title)s\t%(filepath)s\t%(thumbnail)s",
        ]
        if APP_DIR.exists():
            args.extend(["--ffmpeg-location", str(APP_DIR)])
        if bitrate:
            args.extend(["-x", "--audio-format", "mp3", "--audio-quality", f"{bitrate}K"])
        args.append(url)

        self._cli_cancelled = False
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read_cli_output)
        proc.finished.connect(self._on_cli_finished)
        self._cli_process = proc
        proc.start(str(exe_file), args)

    def _read_cli_output(self) -> None:
        proc = self._cli_process
        if proc is None:
            return

        raw = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue

            if line.startswith("[download]"):
                for part in line.split():
                    if part.endswith("%"):
                        try:
                            pct = max(0, min(100, int(float(part[:-1]))))
                            self.progress.setValue(pct)
                            self.status_label.setText(f"Загрузка: {pct}%")
                        except ValueError:
                            pass
                        break
            elif line.startswith("[ExtractAudio]"):
                kbps = self.bitrate_box.currentData()
                self.status_label.setText(
                    f"Конвертация в MP3 ({kbps} kbps)…" if kbps else "Обработка аудио…"
                )
            elif "\t" in line:
                parts = line.split("\t", 2)
                title = parts[0] or "Трек"
                filepath = parts[1] if len(parts) > 1 else ""
                thumb = parts[2] if len(parts) > 2 and parts[2] != "NA" else ""
                if filepath:
                    self.append_track(title, filepath, thumb)

    def _on_cli_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        was_cancelled = self._cli_cancelled
        self._cli_process = None
        self._cli_cancelled = False
        self._finish_download_ui()

        if was_cancelled:
            self.status_label.setText("Загрузка остановлена.")
            return
        if exit_status != QProcess.ExitStatus.NormalExit or exit_code != 0:
            self._show_error(f"yt-dlp завершился с кодом {exit_code}.")

    def _start_lib_download(self, url: str, bitrate: str | None) -> None:
        worker = LibraryDownloadWorker(url, self.out_dir, bitrate)
        worker.status_changed.connect(self.status_label.setText)
        worker.percent_changed.connect(self.progress.setValue)
        worker.track_ready.connect(self.append_track)
        worker.failed.connect(self._show_error)
        worker.finished.connect(self._on_lib_finished)
        self._lib_worker = worker
        worker.start()

    def _on_lib_finished(self) -> None:
        was_stopped = bool(self._lib_worker and self._lib_worker._stop_requested)
        self._lib_worker = None
        self._finish_download_ui()
        if was_stopped:
            self.status_label.setText("Загрузка остановлена.")

    def stop_download(self) -> None:
        if self._cli_process and self._cli_process.state() != QProcess.ProcessState.NotRunning:
            self._cli_cancelled = True
            self.stop_button.setEnabled(False)
            self.status_label.setText("Остановка загрузки…")
            self._cli_process.terminate()
            if not self._cli_process.waitForFinished(2000):
                self._cli_process.kill()
        elif self._lib_worker and self._lib_worker.isRunning():
            self.stop_button.setEnabled(False)
            self.status_label.setText("Остановка загрузки…")
            self._lib_worker.request_stop()

    def _finish_download_ui(self) -> None:
        self.url_input.clear()
        self.stop_button.setEnabled(False)
        self.progress.setVisible(False)
        self.progress.setValue(0)
        if not self._is_busy():
            self._set_controls_enabled(True)

    def _show_error(self, message: str) -> None:
        self.status_label.setText("Ошибка загрузки.")
        QMessageBox.critical(self, "Ошибка загрузки", message)

    def append_track(self, title: str, filepath: str, thumbnail_url: str) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, filepath)

        row = QWidget()
        cover = QLabel("♪")
        cover.setObjectName("coverFallback")
        cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover.setFixedSize(44, 44)

        name_label = QLabel(title)
        name_label.setToolTip(filepath)
        name_label.setWordWrap(True)

        row_layout = QHBoxLayout()
        row_layout.setContentsMargins(8, 6, 8, 6)
        row_layout.setSpacing(12)
        row_layout.addWidget(cover)
        row_layout.addWidget(name_label, 1)
        row.setLayout(row_layout)

        item.setSizeHint(row.sizeHint())
        self.tracks_view.addItem(item)
        self.tracks_view.setItemWidget(item, row)
        self.tracks_view.scrollToItem(item)
        self.status_label.setText(f"Загружен трек: {title}")

        if thumbnail_url:
            req = QNetworkRequest(QUrl(thumbnail_url))
            req.setAttribute(
                QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy,
            )
            reply = self.network.get(req)
            reply.finished.connect(
                lambda r=reply, lbl=cover: self._apply_cover(r, lbl)
            )

    def _apply_cover(self, reply: QNetworkReply, cover: QLabel) -> None:
        try:
            if reply.error() == QNetworkReply.NetworkError.NoError and isValid(cover):
                pix = QPixmap()
                if pix.loadFromData(reply.readAll().data()) and isValid(cover):
                    cover.setText("")
                    cover.setPixmap(self._round_pixmap(pix))
        finally:
            reply.deleteLater()

    @staticmethod
    def _round_pixmap(pix: QPixmap) -> QPixmap:
        scaled = pix.scaled(
            44,
            44,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = (scaled.width() - 44) // 2
        y = (scaled.height() - 44) // 2
        cropped = scaled.copy(x, y, 44, 44)

        out = QPixmap(44, 44)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, 44, 44, 10, 10)
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, cropped)
        painter.end()
        return out

    def open_track(self, item: QListWidgetItem) -> None:
        filepath = item.data(Qt.ItemDataRole.UserRole)
        if filepath and not QDesktopServices.openUrl(QUrl.fromLocalFile(filepath)):
            self.status_label.setText("Не удалось открыть файл трека.")

    def closeEvent(self, event) -> None:
        if self._is_busy():
            self.status_label.setText(
                "Дождитесь завершения текущей операции перед закрытием окна."
            )
            event.ignore()
            return
        event.accept()


def main() -> None:
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
    app = QApplication(sys.argv)
    app.setStyleSheet(THEME_QSS)
    window = NeonDownloaderWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
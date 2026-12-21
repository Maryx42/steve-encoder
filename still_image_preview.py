from PySide6.QtCore import QElapsedTimer, QTimer, Qt
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame


class StillImagePlayer(QMediaPlayer):
    """Display one image with a seekable clock for the existing editor."""

    def __init__(self, parent, duration_ms):
        super().__init__(parent)
        self._duration = duration_ms
        self._image = QImage()
        self._position = 0
        self._state = QMediaPlayer.PlaybackState.StoppedState
        self._error = QMediaPlayer.Error.NoError
        self._ready = False
        self._play_requested = False
        self._has_source = False
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    def setSource(self, source):
        self.stop()
        self._ready = False
        self._has_source = not source.isEmpty()
        self._image = QImage()
        self._error = QMediaPlayer.Error.NoError

        if self._has_source:
            reader = QImageReader(source.toLocalFile())
            reader.setAutoTransform(True)
            self._image = reader.read()
            QTimer.singleShot(0, self._finish_loading)

    def _finish_loading(self):
        if not self._has_source:
            return

        if self._image.isNull():
            self._error = QMediaPlayer.Error.ResourceError
            self.errorOccurred.emit(self._error, "Cannot read this image.")
            return

        self._ready = True
        self.durationChanged.emit(self._duration)
        self.seekableChanged.emit(True)

        if self._play_requested:
            self.play()

        sink = self.videoSink()
        if sink is not None:
            sink.setVideoFrame(QVideoFrame(self._image))

    def duration(self):
        return self._duration if self._ready else 0

    def position(self):
        elapsed = (
            self._clock.elapsed()
            if self._state == QMediaPlayer.PlaybackState.PlayingState
            else 0
        )
        return min(self._duration, self._position + elapsed)

    def setPosition(self, position):
        self._position = max(0, min(self._duration, int(position)))

        if self._state == QMediaPlayer.PlaybackState.PlayingState:
            self._clock.restart()

        self.positionChanged.emit(self._position)

    def playbackState(self):
        return self._state

    def isSeekable(self):
        return self._ready

    def error(self):
        return self._error

    def play(self):
        self._play_requested = True

        if (
            not self._ready
            or self._state == QMediaPlayer.PlaybackState.PlayingState
        ):
            return

        if self._position >= self._duration:
            self.setPosition(0)

        self._clock.start()
        self._state = QMediaPlayer.PlaybackState.PlayingState
        self.playbackStateChanged.emit(self._state)
        self._timer.start()

    def pause(self):
        self._play_requested = False
        self._position = self.position()
        self._timer.stop()

        if self._state != QMediaPlayer.PlaybackState.PausedState:
            self._state = QMediaPlayer.PlaybackState.PausedState
            self.playbackStateChanged.emit(self._state)

    def stop(self):
        self._play_requested = False
        self._timer.stop()
        self._position = 0

        if self._state != QMediaPlayer.PlaybackState.StoppedState:
            self._state = QMediaPlayer.PlaybackState.StoppedState
            self.playbackStateChanged.emit(self._state)

    def _tick(self):
        position = self.position()

        if position >= self._duration:
            self.pause()

        self.positionChanged.emit(position)
"""Qt handles the optional completion sound, including hosts without PortAudio."""

from pathlib import Path
from PySide6.QtCore import QUrl


class AudioPlayer:
    def __init__(self):
        self.sound = None

    def load(self, filepath):
        try:
            from PySide6.QtMultimedia import QSoundEffect

            self.sound = QSoundEffect()
            self.sound.setSource(QUrl.fromLocalFile(str(Path(filepath).resolve())))
        except (ImportError, OSError):
            self.sound = None

    def play(self):
        if self.sound:
            self.sound.play()

    def stop(self):
        if self.sound:
            self.sound.stop()

    def close(self):
        self.stop()
        self.sound = None

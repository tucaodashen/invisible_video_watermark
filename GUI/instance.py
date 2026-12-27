"""User-local, acknowledged file delivery for a second invocation."""

import hashlib
import json
from pathlib import Path
from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from MainEntrance import image_arguments


class Instance:
    def __init__(self, callback, name="IVWNext"):
        self.callback = callback
        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.receive)
        folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        folder.mkdir(exist_ok=True, parents=True)
        namespace = hashlib.sha256(str(folder).encode("utf-8")).hexdigest()[:16]
        self.name = f"{name}-{namespace}"
        self.lock = QLockFile(str(folder / (name + ".lock")))

    def start(self, images):
        if self.lock.tryLock(0):
            QLocalServer.removeServer(self.name)
            if not self.server.listen(self.name):
                raise OSError(self.server.errorString())
            self.callback(images)
            return True
        if images:
            socket = QLocalSocket()
            socket.connectToServer(self.name)
            if not socket.waitForConnected(5000):
                raise RuntimeError("无法连接已运行实例")
            socket.write(json.dumps(images).encode() + b"\n")
            socket.flush()
            if not socket.waitForReadyRead(15000) or bytes(socket.readAll()) != b"OK":
                raise RuntimeError("图片传递未确认")
        return False

    def receive(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.setReadBufferSize(1024 * 1024)
            socket.disconnected.connect(socket.deleteLater)
            socket.readyRead.connect(lambda s=socket: self.handle(s))
            self.handle(socket)

    def handle(self, socket):
        if socket.canReadLine():
            try:
                data = json.loads(bytes(socket.readLine()))
                if isinstance(data, list) and all(isinstance(p, str) for p in data):
                    images = image_arguments(data)
                    if images:
                        self.callback(images)
                        socket.write(b"OK")
                        socket.flush()
            except (ValueError, OSError):
                pass
            socket.disconnectFromServer()
        elif socket.bytesAvailable() >= 1024 * 1024:
            socket.abort()

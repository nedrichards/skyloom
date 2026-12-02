"""Disconnect callbacks when a reusable native widget is permanently retired."""


class SignalConnections:
    def __init__(self):
        self.handlers = []

    def connect(self, widget, name, callback):
        self.handlers.append((widget, widget.connect(name, callback)))

    def disconnect(self):
        for widget, handler in self.handlers:
            widget.disconnect(handler)
        self.handlers.clear()

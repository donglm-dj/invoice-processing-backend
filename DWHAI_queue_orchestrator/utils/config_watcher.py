import logging
import importlib
import threading
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from utils import config

logger = logging.getLogger(__name__)

class ConfigChangeHandler(FileSystemEventHandler):
    def __init__(self, callback):
        self.callback = callback

    def on_modified(self, event):
        if not event.is_directory and '..data' in event.src_path: # K8s updates a symlink
            logger.info(f"ConfigMap file {event.src_path} has been modified.")
            self.callback()

class ConfigWatcher:
    def __init__(self, config_path: str, callback):
        self._observer = Observer()
        self._config_path = config_path
        self.callback = callback
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        event_handler = ConfigChangeHandler(self.callback)
        self._observer.schedule(event_handler, self._config_path, recursive=False)
        self._observer.start()
        logger.info(f"Started watching for changes in {self._config_path}")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self._observer.stop()
        self._observer.join()

    def start(self):
        self._thread.start()

    def stop(self):
        self._observer.stop()
        self._observer.join()

def reload_config():
    """Reloads the config module to get updated values."""
    logger.info("Reloading configuration...")
    importlib.reload(config)
    # After reloading, the new values will be available in the config module.
    # The application components need to be designed to re-read these values.

if __name__ == '__main__':
    # Example usage
    logging.basicConfig(level=logging.INFO)
    # In a real K8s environment, this path would point to the mounted ConfigMap file.
    # For local testing, you can create a dummy file and modify it.
    config_file_path = '.' 
    watcher = ConfigWatcher(config_file_path, reload_config)
    watcher.start()
    try:
        while True:
            time.sleep(5)
            print("QUEUE_BATCH_SIZE:", config.QUEUE_BATCH_SIZE)
    except KeyboardInterrupt:
        watcher.stop()

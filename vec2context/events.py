"""Optional synchronous inotify queue. No thread and no conversation input."""

import os
import time


class Watch:
    def __init__(self, root):
        from inotify_simple import INotify, flags

        self.pid = os.getpid()
        self.until = time.monotonic() + 60
        self.queue = INotify(nonblocking=True)
        self.wd = self.queue.add_watch(root, flags.MODIFY | flags.ATTRIB | flags.CLOSE_WRITE
                                       | flags.MOVED_FROM | flags.MOVED_TO | flags.CREATE
                                       | flags.DELETE | flags.DELETE_SELF | flags.MOVE_SELF
                                       | flags.ONLYDIR | flags.DONT_FOLLOW)
        self.index = None

    def changes(self):
        from inotify_simple import flags

        if self.pid != os.getpid() or time.monotonic() >= self.until:
            return None
        names = set()
        for event in self.queue.read(timeout=0):
            if (event.wd != self.wd or not event.name or event.mask &
                    (flags.Q_OVERFLOW | flags.UNMOUNT | flags.IGNORED |
                     flags.MOVE_SELF | flags.DELETE_SELF)):
                return None
            names.add(event.name)
        return names


def refresh(previous, root):
    try:
        if previous is not None:
            names = previous.changes()
            if names is not None:
                return previous, names
        return Watch(root), None
    except (ImportError, OSError):
        return None, None

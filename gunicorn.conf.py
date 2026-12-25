"""gunicorn reads this file by itself. The command line and GUNICORN_CMD_ARGS (set by Render) win over it."""

workers = 1     # only one: the reminder clock runs inside it
threads = 8     # one slow request must not hold up WhatsApp messages


def post_worker_init(worker):
    """In the worker, after any --preload fork: start VIVID now, so reminders run before the first request."""
    worker.app.callable.start()

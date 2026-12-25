"""How the web server starts in Docker and online. Everything is loaded once, the database is brought up to date, and only
then is the first visitor let in."""
import os

bind = "0.0.0.0:" + (os.environ.get("PORT") or "8000")
workers = int(os.environ.get("WEB_CONCURRENCY") or 2)
threads = 4
timeout = 90            # an AI answer can take a while
preload_app = True


def on_starting(server):
    from django.core.management import call_command
    from django.db import connections
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connections["default"])
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        server.log.info("Updating the database tables...")
        call_command("migrate", interactive=False, verbosity=0)
    connections.close_all()         # each web process opens its own
    server.log.info("Kosha is ready. Open %s", os.environ.get("SITE_URL") or "http://localhost:8001")

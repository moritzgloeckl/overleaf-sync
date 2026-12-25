"""
Runs the real `ols` CLI against a stand-in for Overleaf, to record the README's demo (docs/demo/demo.tape)

The project "on Overleaf" is a local folder (OLSYNC_DEMO_REMOTE); everything else, from the sync decisions to the
output and the prompts, is overleaf-sync's own code. Not used by the package or the tests.
Usage: OLSYNC_DEMO_REMOTE=/some/folder python demo_overleaf.py [ols arguments]
"""

import io
import os
import time
import zipfile

from olsync import olsync as cli

REMOTE = os.environ["OLSYNC_DEMO_REMOTE"]
# Overleaf takes a moment to answer; without a delay the spinners would not show at all
DELAY = float(os.environ.get("OLSYNC_DEMO_DELAY", "0.6"))

PROJECTS = [
    {"id": "thesis", "name": "thesis", "lastUpdated": "2026-12-24T16:42:08"},
    {"id": "paper", "name": "ICML Paper", "lastUpdated": "2026-12-19T09:15:51"},
    {"id": "cv", "name": "Curriculum Vitae", "lastUpdated": "2026-11-03T21:07:33"},
]


class DemoOverleaf:
    def __init__(self, cookie, csrf=None, base_url=cli.BASE_URL):
        self.base_url = base_url

    def all_projects(self):
        time.sleep(DELAY)
        return PROJECTS

    def get_project(self, name):
        time.sleep(DELAY)
        return next((p for p in PROJECTS if p["name"] == name), None)

    def get_project_infos(self, project_id):
        time.sleep(DELAY / 2)
        return {"rootFolder": [{"_id": "root", "docs": [], "fileRefs": [], "folders": []}]}

    def download_project(self, project_id):
        time.sleep(DELAY)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for folder, _, files in os.walk(REMOTE):
                for name in files:
                    path = os.path.join(folder, name)
                    zf.write(path, os.path.relpath(path, REMOTE))
        return buf.getvalue()

    def upload_file(self, project_id, project_infos, name, size, file):
        time.sleep(DELAY / 2)
        path = os.path.join(REMOTE, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(file.read())
        return True


if __name__ == "__main__":
    cli.OverleafClient = DemoOverleaf
    cli.main(prog_name="ols")

import os
import tempfile

from recomp import db


def temp_conn():
    """Fresh database in a temp dir; originals also go under it."""
    d = tempfile.mkdtemp(prefix="recomp-test-")
    os.environ["RECOMP_DATA"] = d
    return db.connect(os.path.join(d, "test.db"))

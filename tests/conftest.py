import os
import tempfile

os.environ.setdefault("BILI_STUDY_DATA", tempfile.mkdtemp(prefix="bili-study-"))

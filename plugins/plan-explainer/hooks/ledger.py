"""The two records approve.py's grants rest on, kept under the Claude config directory.

    pages/<sha256>      a page render.py wrote for publishing, by the digest of its bytes
    artifacts/<slug>    an Artifact a recorded page was published to, private to its owner

A record is an empty file whose name is the fact, so writing one is a single
create and two sessions can never overwrite each other's. Nothing is ever
rewritten, and only `forget_artifact` deletes.

The directory can't come from CLAUDE_PLUGIN_DATA: render.py writes the page
record when the model runs it through Bash, where that variable isn't set, and
the hooks have to read the same place.

Anything here that touches the disk can raise OSError. The callers decide what a failure costs:
for a hook it is a prompt, for the renderer a warning.
"""

import hashlib
import os
import re
import stat

# A slug arrives from a tool call and becomes a file name, so it has to be
# exactly the UUID the server assigns. Lower case only: on a case-insensitive
# filesystem an upper-cased slug would otherwise find the lower-case record.
SLUG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
CHUNK = 1 << 16
# A rendered page is the template plus one plan's explainer: tens of kilobytes.
# The cap keeps a hook from hashing whatever large file it is pointed at.
MAX_PAGE_BYTES = 8 * 1024 * 1024


def state_dir():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude"
    )
    return os.path.join(base, "plan-explainer")


def _page_record(digest):
    return os.path.join(state_dir(), "pages", digest)


def _artifact_record(slug):
    return os.path.join(state_dir(), "artifacts", slug)


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8"):
        pass


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def record_page(path):
    """Called by the renderer on the file it just wrote, so the digest is of what is on disk."""
    _touch(_page_record(file_digest(path)))


def is_rendered_page(path):
    """Whether these bytes are a page the renderer wrote. The path proves nothing, so
    a link or a look-alike name gets no further than its contents do."""
    # Absolute, or the uploader could resolve it from another folder than this one.
    if not isinstance(path, str) or not os.path.isabs(path):
        return False
    try:
        status = os.stat(path)
    except FileNotFoundError:
        return False
    # A regular file only: opening a FIFO would block until the hook timed out.
    if not stat.S_ISREG(status.st_mode) or status.st_size > MAX_PAGE_BYTES:
        return False
    return os.path.isfile(_page_record(file_digest(path)))


def is_slug(slug):
    return isinstance(slug, str) and SLUG.fullmatch(slug) is not None


def record_artifact(slug):
    if is_slug(slug):
        _touch(_artifact_record(slug))


def forget_artifact(slug):
    if is_slug(slug):
        try:
            os.remove(_artifact_record(slug))
        except FileNotFoundError:
            pass


def is_explainer_artifact(slug):
    return is_slug(slug) and os.path.isfile(_artifact_record(slug))

"""atlas_config — the per-project config file shared by `linear_deps.py serve` and `project_report.py collect`.

One JSON file, keyed by the project's slugId, holds what a project declares about itself. Today that is
its delivery model (which branches mean "in staging", "in prod"). Made-up example:

    {"format": "linear-atlas-config/1",
     "projects": {"484d7fc79130": {"delivery": {"format": "delivery-model/1",
         "stages": [{"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
                    {"id": "prod", "label": "En prod", "branches": ["main"], "tag": "v*"}]}}}}

It is a config file and not a table of the SQLite cache on purpose: the cache is disposable (delete it
at will), a declaration of what "prod" means is not.

Path, first hit wins: the `--config` flag, `$LINEAR_ATLAS_CONFIG`, `~/.config/linear-atlas/config.json`.

* `get_delivery` never writes and takes no lock, so it works on a read-only mount.
* `set_delivery` serialises writers (threads of this process, and other processes through an `flock` on
  the sidecar `<config>.lock`, never deleted), re-reads the file under it, writes a
  temporary file in the same directory and `os.replace`s it (readers see the old or the new file, never
  half of one). A file that does not parse is never overwritten: `ConfigError` names it and stops.

Standard library only; the model is validated by `delivery.normalize_model` of linear-project-artifact.
"""
import contextlib
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

try:
    import fcntl
except ImportError:      # not POSIX: writers of one process stay serialised, processes are not
    fcntl = None

# `python -I` drops the script directory from sys.path, and `delivery` lives in the sibling skill.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "linear-project-artifact" / "scripts"))

import delivery  # noqa: E402

CONFIG_FORMAT = "linear-atlas-config/1"
ENV_VAR = "LINEAR_ATLAS_CONFIG"
DEFAULT_PATH = Path.home() / ".config" / "linear-atlas" / "config.json"
FILE_MODE = 0o644        # not a secret: it names branches

_WRITE_LOCK = threading.Lock()


class ConfigError(ValueError):
    """The config file exists but is not a valid linear-atlas config (or holds an invalid model)."""


def config_path(cli_value=None):
    """--config, else $LINEAR_ATLAS_CONFIG (an empty value counts as unset), else the default."""
    chosen = cli_value or os.environ.get(ENV_VAR)
    return Path(chosen).expanduser() if chosen else DEFAULT_PATH


def _load(path):
    """The parsed document, or an empty one when the file does not exist yet."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"format": CONFIG_FORMAT, "projects": {}}
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError("atlas config %s cannot be read: %s" % (path, exc)) from exc
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise ConfigError("atlas config %s is not valid JSON (left untouched): %s" % (path, exc)) from exc
    if not isinstance(doc, dict) or doc.get("format") != CONFIG_FORMAT:
        raise ConfigError("atlas config %s is not a %s document (left untouched)" % (path, CONFIG_FORMAT))
    if not isinstance(doc.get("projects"), dict):
        raise ConfigError("atlas config %s: `projects` must be an object (left untouched)" % path)
    return doc


def _check_slug(slug):
    if not (isinstance(slug, str) and slug):
        raise ValueError("a project slugId is a non-empty string")


def get_delivery(slug, path=None):
    """The project's delivery model (normalised), or None when the file, the entry or its
    `stages` are absent. Lock-free."""
    _check_slug(slug)
    path = Path(path) if path else config_path()
    entry = _load(path)["projects"].get(slug)
    if entry is None:
        return None
    raw = entry.get("delivery") if isinstance(entry, dict) else None
    if raw is None or (isinstance(raw, dict) and "stages" not in raw):   # no stages: the default would fill them in
        return None
    try:
        return delivery.normalize_model(raw)
    except ValueError as exc:
        raise ConfigError("atlas config %s, project %s: delivery model refused:\n  %s"
                          % (path, slug, str(exc).replace("\n", "\n  "))) from exc


def set_delivery(slug, model, path=None):
    """Validate `model` and store it for `slug`; returns the normalised model that was written.

    An invalid model raises ValueError and an unreadable file ConfigError, in both cases before any write."""
    _check_slug(slug)
    clean = delivery.normalize_model(model)
    path = Path(path) if path else config_path()
    with _WRITE_LOCK, _file_lock(path):
        doc = _load(path)                                  # re-read under the lock: keep other writers' work
        entry = doc["projects"].get(slug)
        if not isinstance(entry, dict):
            entry = {}
        entry["delivery"] = clean
        doc["projects"][slug] = entry
        _replace(path, doc)
    return clean


@contextlib.contextmanager
def _file_lock(path):
    """Exclusive advisory lock shared with other processes; only writers take it, so reading stays lock-free."""
    if fcntl is None:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path) + ".lock", "a") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _replace(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".atlas-config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, FILE_MODE)                           # mkstemp creates 0600
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

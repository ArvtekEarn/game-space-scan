"""Read-only file system helpers: sizes without following links or junctions."""
import os
import stat


def _is_link(entry):
    try:
        if entry.is_symlink():
            return True
        if hasattr(entry, "is_junction") and entry.is_junction():
            return True
        st = entry.stat(follow_symlinks=False)
        return bool(getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return True


def walk_files(path, max_depth=None):
    """Yield (path, size, depth) of every regular file under path; never follows links/junctions."""
    stack = [(str(path), 0)]
    while stack:
        d, depth = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if _is_link(e):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if max_depth is None or depth < max_depth:
                                stack.append((e.path, depth + 1))
                        elif e.is_file(follow_symlinks=False):
                            yield e.path, e.stat(follow_symlinks=False).st_size, depth
                    except OSError:
                        continue
        except OSError:
            continue


def dir_size(path):
    total = files = 0
    if not path or not os.path.isdir(path):
        return 0, 0
    for _, size, _ in walk_files(path):
        total += size
        files += 1
    return total, files


def subdirs(path):
    out = []
    try:
        with os.scandir(path) as it:
            for e in it:
                if not _is_link(e) and e.is_dir(follow_symlinks=False):
                    out.append(e)
    except OSError:
        pass
    return out


def has_exe(path, depth=3):
    for p, _, _ in walk_files(path, max_depth=depth):
        if p.lower().endswith(".exe"):
            return True
    return False


def norm(p):
    return os.path.normcase(os.path.normpath(str(p))).rstrip("\\/").lower()

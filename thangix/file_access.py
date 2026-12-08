import errno
import os
from pathlib import Path
import stat


class FileAccessError(Exception):
    pass


def secure_file_access_supported():
    return (
        os.name == "posix"
        and hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
        and os.open in os.supports_dir_fd
        and os.mkdir in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
    )


def _directory_flags():
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _open_directory_chain(path):
    current = os.open("/", _directory_flags())
    try:
        for part in Path(path).parts[1:]:
            child = os.open(part, _directory_flags(), dir_fd=current)
            os.close(current)
            current = child
        return current
    except Exception:
        os.close(current)
        raise


def _open_data_root(file_root):
    parent = _open_directory_chain(file_root)
    try:
        try:
            os.mkdir(".thangix_data", mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
        return os.open(".thangix_data", _directory_flags(), dir_fd=parent)
    finally:
        os.close(parent)


def _open_parent(root_fd, parts):
    current = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, _directory_flags(), dir_fd=current)
            os.close(current)
            current = child
        return current
    except Exception:
        os.close(current)
        raise


def _write_all(fd, content):
    view = memoryview(content)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("file write made no progress")
        view = view[written:]


def _reject_non_regular_or_linked(info):
    if stat.S_ISLNK(info.st_mode):
        raise FileAccessError("symbolic links are not allowed in file paths")
    if not stat.S_ISREG(info.st_mode):
        raise FileAccessError("file target is not a regular file")
    if info.st_nlink != 1:
        raise FileAccessError("hard-linked files are not allowed in file paths")


def secure_file_call(file_root, name, relative, text=None):
    parts = Path(relative).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise FileAccessError("file path must name a file inside the Thangix data directory")

    root_fd = None
    parent_fd = None
    file_fd = None
    try:
        root_fd = _open_data_root(file_root)
        parent_fd = _open_parent(root_fd, parts)
        filename = parts[-1]

        if name == "exists":
            try:
                info = os.stat(filename, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                return False
            if stat.S_ISLNK(info.st_mode):
                raise FileAccessError("symbolic links are not allowed in file paths")
            if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
                raise FileAccessError("hard-linked files are not allowed in file paths")
            return stat.S_ISREG(info.st_mode)

        if name == "read_text":
            try:
                file_fd = os.open(
                    filename,
                    os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                    dir_fd=parent_fd,
                )
            except FileNotFoundError:
                raise FileAccessError("file does not exist") from None
            _reject_non_regular_or_linked(os.fstat(file_fd))
            with os.fdopen(file_fd, "rb") as stream:
                file_fd = None
                content = stream.read(1_000_001)
            if len(content) > 1_000_000:
                raise FileAccessError("file exceeds 1 MB limit")
            try:
                return content.decode("utf-8")
            except UnicodeDecodeError:
                raise FileAccessError("unable to read UTF-8 text file") from None

        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_NOFOLLOW
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        if name == "append_text":
            flags |= os.O_APPEND
        file_fd = os.open(filename, flags, 0o600, dir_fd=parent_fd)
        info = os.fstat(file_fd)
        _reject_non_regular_or_linked(info)

        encoded = text.encode("utf-8")
        if name == "append_text":
            if info.st_size + len(encoded) > 1_000_000:
                raise FileAccessError("file exceeds 1 MB limit")
        else:
            os.ftruncate(file_fd, 0)

        _write_all(file_fd, encoded)
        return len(text)
    except FileAccessError:
        raise
    except (OSError, ValueError) as error:
        if getattr(error, "errno", None) in (errno.ELOOP, errno.ENOTDIR):
            raise FileAccessError("symbolic links are not allowed in file paths") from None
        if getattr(error, "errno", None) == errno.ENOENT and name == "read_text":
            raise FileAccessError("file does not exist") from None
        raise FileAccessError("unable to access file inside the Thangix data directory") from None
    finally:
        if file_fd is not None:
            os.close(file_fd)
        if parent_fd is not None:
            os.close(parent_fd)
        if root_fd is not None:
            os.close(root_fd)

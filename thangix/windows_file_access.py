import ctypes
import ntpath
import os
from pathlib import PureWindowsPath

from .file_access import FileAccessError


_FILE_READ_DATA = 0x0001
_FILE_WRITE_DATA = 0x0002
_FILE_APPEND_DATA = 0x0004
_FILE_LIST_DIRECTORY = 0x0001
_FILE_READ_ATTRIBUTES = 0x0080
_SYNCHRONIZE = 0x00100000
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_OPEN_EXISTING = 3
_OPEN_ALWAYS = 4
_FILE_ATTRIBUTE_DIRECTORY = 0x0010
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_ATTRIBUTE_TAG_INFO_CLASS = 9
_FILE_STANDARD_INFO_CLASS = 1
_ERROR_FILE_NOT_FOUND = 2
_ERROR_PATH_NOT_FOUND = 3
_ERROR_ALREADY_EXISTS = 183
_MAX_FILE_SIZE = 1_000_000


class _FileAttributeTagInfo(ctypes.Structure):
    _fields_ = [("FileAttributes", ctypes.c_uint32), ("ReparseTag", ctypes.c_uint32)]


class _FileStandardInfo(ctypes.Structure):
    _fields_ = [
        ("AllocationSize", ctypes.c_int64),
        ("EndOfFile", ctypes.c_int64),
        ("NumberOfLinks", ctypes.c_uint32),
        ("DeletePending", ctypes.c_ubyte),
        ("Directory", ctypes.c_ubyte),
    ]


def secure_file_access_supported():
    return os.name == "nt"


def _is_local_drive(drive):
    return (
        len(drive) == 2
        and drive[0].isalpha()
        and drive[1] == ":"
    ) or (
        len(drive) == 6
        and drive[:4].lower() == "\\\\?\\"
        and drive[4].isalpha()
        and drive[5] == ":"
    )


def _api():
    if os.name != "nt":
        raise FileAccessError("Windows handle-based file access is unavailable")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ]
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.GetFileInformationByHandleEx.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
    ]
    kernel32.GetFileInformationByHandleEx.restype = ctypes.c_int
    kernel32.GetFinalPathNameByHandleW.argtypes = [
        ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
    ]
    kernel32.GetFinalPathNameByHandleW.restype = ctypes.c_uint32
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.CreateDirectoryW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
    kernel32.CreateDirectoryW.restype = ctypes.c_int
    return kernel32


def _win_error():
    return ctypes.get_last_error()


def _raise_windows_error(error):
    if error == _ERROR_FILE_NOT_FOUND:
        raise FileAccessError("file does not exist")
    if error == _ERROR_PATH_NOT_FOUND:
        raise FileAccessError("directory does not exist")
    raise FileAccessError("unable to access file inside the Thangix data directory")


def _open_handle(api, path, access, disposition, directory=False):
    flags = _FILE_FLAG_OPEN_REPARSE_POINT
    if directory:
        flags |= _FILE_FLAG_BACKUP_SEMANTICS
    handle = api.CreateFileW(
        path,
        access,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE,
        None,
        disposition,
        flags,
        None,
    )
    if handle == ctypes.c_void_p(-1).value:
        _raise_windows_error(_win_error())
    return handle


def _query(api, handle, info_class, info):
    if not api.GetFileInformationByHandleEx(
        handle, info_class, ctypes.byref(info), ctypes.sizeof(info)
    ):
        raise FileAccessError("unable to inspect the opened file handle")


def _final_path(api, handle):
    buffer = ctypes.create_unicode_buffer(32768)
    length = api.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise FileAccessError("unable to verify the opened file path")
    return buffer.value


def _normalized(path):
    value = path
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return ntpath.normcase(ntpath.normpath(value))


def _same_path(actual, expected):
    return _normalized(actual) == _normalized(expected)


def _inspect_directory(api, handle, expected):
    attributes = _FileAttributeTagInfo()
    _query(api, handle, _FILE_ATTRIBUTE_TAG_INFO_CLASS, attributes)
    if attributes.FileAttributes & _FILE_ATTRIBUTE_REPARSE_POINT:
        raise FileAccessError("symbolic links and reparse points are not allowed in file paths")
    if not attributes.FileAttributes & _FILE_ATTRIBUTE_DIRECTORY:
        raise FileAccessError("file path component is not a directory")
    actual = _final_path(api, handle)
    if not _same_path(actual, expected):
        raise FileAccessError("file path resolved outside its expected directory")
    return actual


def _inspect_file(api, handle, expected, allow_directory=False):
    attributes = _FileAttributeTagInfo()
    standard = _FileStandardInfo()
    _query(api, handle, _FILE_ATTRIBUTE_TAG_INFO_CLASS, attributes)
    _query(api, handle, _FILE_STANDARD_INFO_CLASS, standard)
    if attributes.FileAttributes & _FILE_ATTRIBUTE_REPARSE_POINT:
        raise FileAccessError("symbolic links and reparse points are not allowed in file paths")
    if standard.Directory or attributes.FileAttributes & _FILE_ATTRIBUTE_DIRECTORY:
        if allow_directory:
            return None
        raise FileAccessError("file target is not a regular file")
    if standard.NumberOfLinks != 1:
        raise FileAccessError("hard-linked files are not allowed in file paths")
    actual = _final_path(api, handle)
    if not _same_path(actual, expected):
        raise FileAccessError("file path resolved outside its expected directory")
    return standard


def _open_project_root(api, file_root, handles):
    absolute = ntpath.abspath(os.fspath(file_root))
    drive, tail = ntpath.splitdrive(absolute)
    if not _is_local_drive(drive):
        raise FileAccessError("Windows file access requires a local drive path")

    current_path = drive + "\\"
    current = _open_handle(
        api,
        current_path,
        _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE,
        _OPEN_EXISTING,
        directory=True,
    )
    handles.append(current)
    current_path = _inspect_directory(api, current, current_path)

    components = [part for part in tail.split("\\") if part]
    for component in components:
        expected = ntpath.join(current_path, component)
        child = _open_handle(
            api,
            expected,
            _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE,
            _OPEN_EXISTING,
            directory=True,
        )
        handles.append(child)
        current_path = _inspect_directory(api, child, expected)
    return current_path


def _validate_relative_parts(relative):
    parts = PureWindowsPath(relative).parts
    if not parts:
        raise FileAccessError("file path must name a file inside the Thangix data directory")
    for part in parts:
        stem = part.split(".", 1)[0].upper()
        if (
            part in ("", ".", "..")
            or ":" in part
            or part.endswith((".", " "))
            or stem in {"CON", "PRN", "AUX", "NUL"}
            or (len(stem) == 4 and stem[:3] in {"COM", "LPT"} and stem[3] in "123456789")
        ):
            raise FileAccessError("file path must name a regular file inside the Thangix data directory")
    return parts


def _open_data_root(api, project_path, handles):
    data_path = ntpath.join(project_path, ".thangix_data")
    if not api.CreateDirectoryW(data_path, None):
        error = _win_error()
        if error != _ERROR_ALREADY_EXISTS:
            _raise_windows_error(error)
    handle = _open_handle(
        api,
        data_path,
        _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE,
        _OPEN_EXISTING,
        directory=True,
    )
    handles.append(handle)
    return _inspect_directory(api, handle, data_path)


def _open_parent_directories(api, root_path, parts, handles):
    current_path = root_path
    for component in parts[:-1]:
        expected = ntpath.join(current_path, component)
        handle = _open_handle(
            api,
            expected,
            _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES | _SYNCHRONIZE,
            _OPEN_EXISTING,
            directory=True,
        )
        handles.append(handle)
        current_path = _inspect_directory(api, handle, expected)
    return current_path


def secure_file_call(file_root, name, relative, text=None):
    api = _api()
    parts = _validate_relative_parts(relative)
    handles = []
    file_handle = None
    try:
        project_path = _open_project_root(api, file_root, handles)
        data_path = _open_data_root(api, project_path, handles)
        try:
            parent_path = _open_parent_directories(api, data_path, parts, handles)
        except FileAccessError as error:
            if name == "exists" and str(error) == "directory does not exist":
                return False
            raise
        expected = ntpath.join(parent_path, parts[-1])

        if name == "exists":
            try:
                file_handle = _open_handle(
                    api, expected, _FILE_READ_ATTRIBUTES, _OPEN_EXISTING, directory=True
                )
            except FileAccessError as error:
                if str(error) == "file does not exist" or str(error) == "directory does not exist":
                    return False
                raise
            return _inspect_file(api, file_handle, expected, allow_directory=True) is not None

        access = _FILE_READ_DATA | _FILE_READ_ATTRIBUTES
        disposition = _OPEN_EXISTING
        if name in ("write_text", "append_text"):
            access |= _FILE_WRITE_DATA | _FILE_APPEND_DATA
            disposition = _OPEN_ALWAYS
        file_handle = _open_handle(api, expected, access, disposition, directory=True)
        standard = _inspect_file(api, file_handle, expected)

        import msvcrt

        fd = msvcrt.open_osfhandle(
            file_handle,
            os.O_RDWR | os.O_BINARY if name in ("write_text", "append_text") else os.O_RDONLY | os.O_BINARY,
        )
        file_handle = None
        mode = "rb" if name == "read_text" else "ab" if name == "append_text" else "wb"
        with os.fdopen(fd, mode) as stream:
            if name == "read_text":
                content = stream.read(_MAX_FILE_SIZE + 1)
                if len(content) > _MAX_FILE_SIZE:
                    raise FileAccessError("file exceeds 1 MB limit")
                try:
                    return content.decode("utf-8")
                except UnicodeDecodeError:
                    raise FileAccessError("unable to read UTF-8 text file") from None

            encoded = text.encode("utf-8")
            if name == "append_text" and standard.EndOfFile + len(encoded) > _MAX_FILE_SIZE:
                raise FileAccessError("file exceeds 1 MB limit")
            if name == "write_text" and len(encoded) > _MAX_FILE_SIZE:
                raise FileAccessError("file exceeds 1 MB limit")
            stream.write(encoded)
            return len(text)
    finally:
        if file_handle is not None:
            api.CloseHandle(file_handle)
        for handle in reversed(handles):
            api.CloseHandle(handle)

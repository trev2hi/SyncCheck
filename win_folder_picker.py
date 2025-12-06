"""
Windows-specific folder picker using IFileDialog (COM) to enable browsing
to devices like USB-connected phones that appear under "This PC".

Falls back gracefully on non-Windows platforms.
"""
from __future__ import annotations

import sys
from typing import Optional, Tuple

# Only available on Windows
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    import ctypes.wintypes

    # COM initialization
    ole32 = ctypes.windll.ole32
    shell32 = ctypes.windll.shell32

    # GUID structure
    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", wintypes.BYTE * 8),
        ]

    # CLSIDs and IIDs
    CLSID_FileOpenDialog = GUID(0xDC1C5A9C, 0xE88A, 0x4DDE, (0xA5, 0xA1, 0x60, 0xF8, 0x2A, 0x20, 0xAE, 0xF7))
    IID_IFileDialog = GUID(0x42F85136, 0xDB7E, 0x439C, (0x85, 0xF1, 0xE4, 0x07, 0x5D, 0x13, 0x5F, 0xC8))
    IID_IShellItem = GUID(0x43826D1E, 0xE718, 0x42EE, (0xBC, 0x55, 0xA1, 0xE2, 0x61, 0xC3, 0x7B, 0xFE))
    IID_IShellItem2 = GUID(0x7E9FB0D3, 0x919F, 0x4307, (0xAB, 0x2E, 0x9B, 0x18, 0x63, 0x10, 0x6C, 0x93))
    
    # CLSID for ShellItem
    CLSID_ShellItem = GUID(0x43826D1E, 0xE718, 0x42EE, (0xBC, 0x55, 0xA1, 0xE2, 0x61, 0xC3, 0x7B, 0xFE))
    
    # Known Folder IDs
    FOLDERID_ComputerFolder = GUID(0x0AC0837C, 0xBBF8, 0x452A, (0x85, 0x0D, 0x79, 0xD0, 0x8E, 0x66, 0x7C, 0xA7))

    # FOS flags for IFileDialog
    FOS_PICKFOLDERS = 0x00000020
    FOS_FORCEFILESYSTEM = 0x00000040
    FOS_NOVALIDATE = 0x00000100

    # SIGDN values for GetDisplayName
    SIGDN_FILESYSPATH = 0x80058000
    SIGDN_DESKTOPABSOLUTEPARSING = 0x80028000

    # CLSCTX
    CLSCTX_INPROC_SERVER = 0x1

    # IFileDialog vtable offsets (zero-based index * pointer size)
    # IUnknown: QueryInterface(0), AddRef(1), Release(2)
    # IModalWindow: Show(3)
    # IFileDialog: SetFileTypes(4), SetFileTypeIndex(5), GetFileTypeIndex(6),
    #              Advise(7), Unadvise(8), SetOptions(9), GetOptions(10),
    #              SetDefaultFolder(11), SetFolder(12), GetFolder(13),
    #              GetCurrentSelection(14), SetFileName(15), GetFileName(16),
    #              SetTitle(17), SetOkButtonLabel(18), SetFileNameLabel(19),
    #              GetResult(20), ...
    
    PTR_SIZE = ctypes.sizeof(ctypes.c_void_p)
    
    # SHCreateItemFromParsingName function
    shell32.SHCreateItemFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
    
    # SHGetKnownFolderPath function
    # Note: ppszPath is PWSTR* (pointer to pointer to wide char)
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.POINTER(ctypes.c_wchar_p))]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long

    def _call_method(obj_ptr, vtable_index, *args, arg_types=None, restype=ctypes.c_long):
        """Call a COM method by vtable index.
        
        Note: We use c_long instead of HRESULT as the default restype because
        HRESULT causes ctypes to auto-raise OSError on failure codes, but we
        want to handle failures gracefully (e.g., SIGDN_FILESYSPATH fails for MTP).
        """
        vtable = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.c_void_p)).contents
        vtable = ctypes.cast(vtable, ctypes.POINTER(ctypes.c_void_p * 30)).contents
        method_ptr = vtable[vtable_index]
        # Build the function prototype
        if arg_types is None:
            # Default: all args are c_void_p (works for simple cases)
            all_arg_types = [ctypes.c_void_p] * (1 + len(args))
        else:
            all_arg_types = [ctypes.c_void_p] + list(arg_types)
        func_type = ctypes.WINFUNCTYPE(restype, *all_arg_types)
        func = func_type(method_ptr)
        return func(obj_ptr, *args)

    def _create_shell_item_from_path(path: str) -> Optional[ctypes.c_void_p]:
        """Create an IShellItem from a filesystem path."""
        shell_item_ptr = ctypes.c_void_p()
        hr = shell32.SHCreateItemFromParsingName(
            path,
            None,
            ctypes.byref(IID_IShellItem),
            ctypes.byref(shell_item_ptr)
        )
        if hr == 0 and shell_item_ptr.value:
            return shell_item_ptr
        return None
    
    def _get_computer_folder() -> Optional[ctypes.c_void_p]:
        """Get IShellItem for 'This PC'."""
        # SHGetKnownFolderPath returns PWSTR* (pointer to pointer)
        # Create a variable to hold the pointer to the string
        path_ptr = ctypes.POINTER(ctypes.c_wchar_p)()
        hr = shell32.SHGetKnownFolderPath(
            ctypes.byref(FOLDERID_ComputerFolder),
            0,  # KF_FLAG_DEFAULT
            None,
            ctypes.byref(path_ptr)
        )
        if hr == 0 and path_ptr and path_ptr.contents:
            try:
                path_str = path_ptr.contents.value
                if path_str:
                    return _create_shell_item_from_path(path_str)
            finally:
                if path_ptr.contents:
                    ole32.CoTaskMemFree(path_ptr.contents)
        return None

    def pick_folder_windows(title: str = "Select Folder", hwnd: Optional[int] = None, initial_dir: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
        """
        Open a modern Windows folder picker dialog.
        
        Args:
            title: Dialog title
            hwnd: Parent window handle
            initial_dir: Initial directory to open in (if None or invalid, opens in This PC)
        
        Returns:
            (filesystem_path, display_name) where filesystem_path is None if
            the selected item has no filesystem path (e.g., MTP device root).
        """
        ole32.CoInitialize(None)
        try:
            # Create IFileDialog instance
            dialog_ptr = ctypes.c_void_p()
            hr = ole32.CoCreateInstance(
                ctypes.byref(CLSID_FileOpenDialog),
                None,
                CLSCTX_INPROC_SERVER,
                ctypes.byref(IID_IFileDialog),
                ctypes.byref(dialog_ptr),
            )
            if hr != 0:
                return None, None

            try:
                # Get current options
                options = wintypes.DWORD()
                hr = _call_method(dialog_ptr, 10, ctypes.byref(options),
                                  arg_types=[ctypes.POINTER(wintypes.DWORD)])  # GetOptions
                if hr != 0:
                    return None, None

                # Set options: pick folders, don't force filesystem (allow MTP browsing)
                # We remove FOS_FORCEFILESYSTEM to allow seeing MTP devices
                new_options = options.value | FOS_PICKFOLDERS | FOS_NOVALIDATE
                hr = _call_method(dialog_ptr, 9, wintypes.DWORD(new_options),
                                  arg_types=[wintypes.DWORD])  # SetOptions
                if hr != 0:
                    return None, None

                # Set initial folder
                initial_shell_item = None
                if initial_dir:
                    # Try to create shell item from the provided path
                    initial_shell_item = _create_shell_item_from_path(initial_dir)
                
                # If initial_dir was None or invalid, use This PC
                if not initial_shell_item:
                    initial_shell_item = _get_computer_folder()
                
                if initial_shell_item:
                    # SetFolder (vtable index 12)
                    hr = _call_method(dialog_ptr, 12, initial_shell_item,
                                      arg_types=[ctypes.c_void_p])  # SetFolder
                    # Release the shell item
                    _call_method(initial_shell_item, 2, arg_types=[], restype=wintypes.ULONG)  # Release

                # Set title
                if title:
                    title_wstr = ctypes.c_wchar_p(title)
                    _call_method(dialog_ptr, 17, title_wstr,
                                 arg_types=[ctypes.c_wchar_p])  # SetTitle

                # Show dialog
                parent_hwnd = wintypes.HWND(hwnd) if hwnd else wintypes.HWND(0)
                hr = _call_method(dialog_ptr, 3, parent_hwnd,
                                  arg_types=[wintypes.HWND])  # Show
                if hr != 0:  # User cancelled or error
                    return None, None

                # Get result
                shell_item_ptr = ctypes.c_void_p()
                hr = _call_method(dialog_ptr, 20, ctypes.byref(shell_item_ptr),
                                  arg_types=[ctypes.POINTER(ctypes.c_void_p)])  # GetResult
                if hr != 0 or not shell_item_ptr:
                    return None, None

                try:
                    # Try to get filesystem path
                    fs_path = None
                    path_ptr = ctypes.c_wchar_p()
                    # IShellItem::GetDisplayName vtable index 5
                    hr = _call_method(shell_item_ptr, 5, wintypes.DWORD(SIGDN_FILESYSPATH), ctypes.byref(path_ptr),
                                      arg_types=[wintypes.DWORD, ctypes.POINTER(ctypes.c_wchar_p)])
                    if hr == 0 and path_ptr.value:
                        fs_path = path_ptr.value
                        ole32.CoTaskMemFree(path_ptr)

                    # Get display name (always try)
                    display_name = None
                    name_ptr = ctypes.c_wchar_p()
                    hr = _call_method(shell_item_ptr, 5, wintypes.DWORD(SIGDN_DESKTOPABSOLUTEPARSING), ctypes.byref(name_ptr),
                                      arg_types=[wintypes.DWORD, ctypes.POINTER(ctypes.c_wchar_p)])
                    if hr == 0 and name_ptr.value:
                        display_name = name_ptr.value
                        ole32.CoTaskMemFree(name_ptr)

                    return fs_path, display_name

                finally:
                    # Release IShellItem
                    _call_method(shell_item_ptr, 2, arg_types=[], restype=wintypes.ULONG)  # Release

            finally:
                # Release IFileDialog
                _call_method(dialog_ptr, 2, arg_types=[], restype=wintypes.ULONG)  # Release

        finally:
            ole32.CoUninitialize()

else:
    def pick_folder_windows(title: str = "Select Folder", hwnd: Optional[int] = None, initial_dir: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
        """Stub for non-Windows platforms."""
        return None, None


def pick_folder(title: str = "Select Folder", parent_hwnd: Optional[int] = None, initial_dir: Optional[str] = None) -> Tuple[Optional[str], Optional[str], str]:
    """
    Cross-platform folder picker that uses the modern Windows dialog on Windows.
    
    Args:
        title: Dialog title
        parent_hwnd: Parent window handle
        initial_dir: Initial directory to open in (if None or invalid, opens in This PC)
    
    Returns:
        (filesystem_path, display_name, error_message)
        - filesystem_path: The usable path, or None if not available
        - display_name: Human-readable name of selection
        - error_message: Empty string on success, message if MTP-only path selected
    """
    if sys.platform == "win32":
        fs_path, display_name = pick_folder_windows(title, parent_hwnd, initial_dir)
        
        if fs_path is None and display_name is None:
            # User cancelled
            return None, None, ""
        
        if fs_path is None and display_name is not None:
            # MTP-only path - no filesystem access
            return None, display_name, (
                f"The selected location '{display_name}' is an MTP device.\n\n"
                "This device doesn't expose a standard filesystem path. "
                "To scan files from this device, please copy them to a local folder first, "
                "or use a tool like Android File Transfer to mount it as a drive."
            )
        
        return fs_path, display_name, ""
    
    # Non-Windows: return None to signal caller should use tkinter dialog
    return None, None, ""


def is_windows() -> bool:
    """Check if running on Windows."""
    return sys.platform == "win32"


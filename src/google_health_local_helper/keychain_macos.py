"""macOS Keychain access through Security.framework.

This path has no `security -i` 4095-character line limit, never places secrets
in process arguments, and updates items in place without deleting first.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import platform
from ctypes import POINTER, byref, c_void_p

from google_health_local_helper.errors import StorageError

ERR_SEC_SUCCESS = 0
ERR_SEC_ITEM_NOT_FOUND = -25300
ERR_SEC_DUPLICATE_ITEM = -25299
K_CF_STRING_ENCODING_UTF8 = 0x08000100


class MacOSSecurityBackend:
    """Generic-password Keychain backend using SecItem* APIs."""

    def __init__(self) -> None:
        if platform.system() != "Darwin":
            raise StorageError("Security.framework is only available on macOS.")
        security_path = (
            ctypes.util.find_library("Security")
            or "/System/Library/Frameworks/Security.framework/Security"
        )
        cf_path = (
            ctypes.util.find_library("CoreFoundation")
            or "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        try:
            self._sec = ctypes.cdll.LoadLibrary(security_path)
            self._cf = ctypes.cdll.LoadLibrary(cf_path)
        except OSError as exc:
            raise StorageError("Unable to load macOS Security.framework.") from exc
        self._bind()

    def get(self, service: str, account: str) -> str | None:
        query_refs: list[int] = []
        try:
            query = self._query_dict(service, account, query_refs, return_data=True)
            result = c_void_p()
            status = int(self._sec.SecItemCopyMatching(query, byref(result)))
            if status == ERR_SEC_ITEM_NOT_FOUND:
                return None
            if status != ERR_SEC_SUCCESS or not result.value:
                raise StorageError("Unable to read a secret from the macOS Keychain.")
            try:
                length = int(self._cf.CFDataGetLength(result))
                pointer = self._cf.CFDataGetBytePtr(result)
                if length <= 0 or not pointer:
                    return None
                raw = ctypes.string_at(pointer, length)
            finally:
                self._cf.CFRelease(result)
            return raw.decode("utf-8")
        finally:
            self._release_all(query_refs)

    def set(self, service: str, account: str, value: str) -> None:
        payload = value.encode("utf-8")
        status = self._update(service, account, payload)
        if status == ERR_SEC_ITEM_NOT_FOUND:
            status = self._add(service, account, payload)
            if status == ERR_SEC_DUPLICATE_ITEM:
                status = self._update(service, account, payload)
        if status != ERR_SEC_SUCCESS:
            raise StorageError("Unable to store a secret in the macOS Keychain.")

    def delete(self, service: str, account: str) -> None:
        refs: list[int] = []
        try:
            query = self._query_dict(service, account, refs, return_data=False)
            status = int(self._sec.SecItemDelete(query))
            if status not in {ERR_SEC_SUCCESS, ERR_SEC_ITEM_NOT_FOUND}:
                raise StorageError("Unable to delete a secret from the macOS Keychain.")
        finally:
            self._release_all(refs)

    def _update(self, service: str, account: str, payload: bytes) -> int:
        query_refs: list[int] = []
        update_refs: list[int] = []
        try:
            query = self._query_dict(service, account, query_refs, return_data=False)
            data_ref = self._cfdata(payload)
            update_refs.append(data_ref)
            attributes = self._dictionary(
                [self._kSecValueData],
                [data_ref],
            )
            update_refs.append(attributes)
            return int(self._sec.SecItemUpdate(query, attributes))
        finally:
            self._release_all(query_refs)
            self._release_all(update_refs)

    def _add(self, service: str, account: str, payload: bytes) -> int:
        refs: list[int] = []
        try:
            service_ref = self._cfstr(service)
            account_ref = self._cfstr(account)
            data_ref = self._cfdata(payload)
            refs.extend([service_ref, account_ref, data_ref])
            attributes = self._dictionary(
                [self._kSecClass, self._kSecAttrService, self._kSecAttrAccount, self._kSecValueData],
                [self._kSecClassGenericPassword, service_ref, account_ref, data_ref],
            )
            refs.append(attributes)
            return int(self._sec.SecItemAdd(attributes, None))
        finally:
            self._release_all(refs)

    def _query_dict(
        self,
        service: str,
        account: str,
        refs: list[int],
        *,
        return_data: bool,
    ) -> int:
        service_ref = self._cfstr(service)
        account_ref = self._cfstr(account)
        refs.extend([service_ref, account_ref])
        keys = [self._kSecClass, self._kSecAttrService, self._kSecAttrAccount]
        values = [self._kSecClassGenericPassword, service_ref, account_ref]
        if return_data:
            keys.extend([self._kSecReturnData, self._kSecMatchLimit])
            values.extend([self._kCFBooleanTrue, self._kSecMatchLimitOne])
        query = self._dictionary(keys, values)
        refs.append(query)
        return query

    def _dictionary(self, keys: list[int], values: list[int]) -> int:
        count = len(keys)
        key_array = (c_void_p * count)(*keys)
        value_array = (c_void_p * count)(*values)
        created = self._cf.CFDictionaryCreate(
            None,
            key_array,
            value_array,
            count,
            self._key_callbacks,
            self._value_callbacks,
        )
        if not created:
            raise StorageError("Unable to build a Keychain query.")
        return int(created)

    def _cfstr(self, text: str) -> int:
        created = self._cf.CFStringCreateWithCString(
            None,
            text.encode("utf-8"),
            K_CF_STRING_ENCODING_UTF8,
        )
        if not created:
            raise StorageError("Unable to encode a Keychain attribute.")
        return int(created)

    def _cfdata(self, payload: bytes) -> int:
        buffer = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload) if payload else (ctypes.c_ubyte * 0)()
        created = self._cf.CFDataCreate(None, buffer, len(payload))
        if not created:
            raise StorageError("Unable to encode a Keychain secret.")
        return int(created)

    def _release_all(self, refs: list[int]) -> None:
        for ref in refs:
            if ref:
                self._cf.CFRelease(ref)

    def _bind(self) -> None:
        self._cf.CFStringCreateWithCString.restype = c_void_p
        self._cf.CFStringCreateWithCString.argtypes = [c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        self._cf.CFDataCreate.restype = c_void_p
        self._cf.CFDataCreate.argtypes = [c_void_p, ctypes.c_void_p, ctypes.c_long]
        self._cf.CFDataGetLength.restype = ctypes.c_long
        self._cf.CFDataGetLength.argtypes = [c_void_p]
        self._cf.CFDataGetBytePtr.restype = ctypes.c_void_p
        self._cf.CFDataGetBytePtr.argtypes = [c_void_p]
        self._cf.CFDictionaryCreate.restype = c_void_p
        self._cf.CFDictionaryCreate.argtypes = [
            c_void_p,
            POINTER(c_void_p),
            POINTER(c_void_p),
            ctypes.c_long,
            c_void_p,
            c_void_p,
        ]
        self._cf.CFRelease.restype = None
        self._cf.CFRelease.argtypes = [c_void_p]

        self._sec.SecItemAdd.restype = ctypes.c_int32
        self._sec.SecItemAdd.argtypes = [c_void_p, POINTER(c_void_p)]
        self._sec.SecItemUpdate.restype = ctypes.c_int32
        self._sec.SecItemUpdate.argtypes = [c_void_p, c_void_p]
        self._sec.SecItemCopyMatching.restype = ctypes.c_int32
        self._sec.SecItemCopyMatching.argtypes = [c_void_p, POINTER(c_void_p)]
        self._sec.SecItemDelete.restype = ctypes.c_int32
        self._sec.SecItemDelete.argtypes = [c_void_p]

        self._kSecClass = _symbol_ptr(self._sec, "kSecClass")
        self._kSecClassGenericPassword = _symbol_ptr(self._sec, "kSecClassGenericPassword")
        self._kSecAttrService = _symbol_ptr(self._sec, "kSecAttrService")
        self._kSecAttrAccount = _symbol_ptr(self._sec, "kSecAttrAccount")
        self._kSecValueData = _symbol_ptr(self._sec, "kSecValueData")
        self._kSecReturnData = _symbol_ptr(self._sec, "kSecReturnData")
        self._kSecMatchLimit = _symbol_ptr(self._sec, "kSecMatchLimit")
        self._kSecMatchLimitOne = _symbol_ptr(self._sec, "kSecMatchLimitOne")
        self._kCFBooleanTrue = _symbol_ptr(self._cf, "kCFBooleanTrue")
        self._key_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(self._cf, "kCFTypeDictionaryKeyCallBacks")
        )
        self._value_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(self._cf, "kCFTypeDictionaryValueCallBacks")
        )


def _symbol_ptr(library: ctypes.CDLL, name: str) -> int:
    return int(c_void_p.in_dll(library, name).value or 0)


def security_framework_available() -> bool:
    if platform.system() != "Darwin":
        return False
    try:
        MacOSSecurityBackend()
    except StorageError:
        return False
    return True

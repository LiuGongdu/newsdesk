"""仅在用户勾选记住密钥时使用 Windows 当前用户的数据保护服务。"""
import ctypes as ct
from ctypes import wintypes


class Blob(ct.Structure):
    _fields_ = [("size", wintypes.DWORD), ("ptr", ct.c_void_p)]

    def __init__(self, data=b""):
        super().__init__()
        if data:
            self.buffer = ct.create_string_buffer(data)
            self.size, self.ptr = len(data), ct.addressof(self.buffer)


def transform(data, endpoint, *, decrypt):
    src, extra, output = Blob(data), Blob(endpoint.encode()), Blob()
    api = ct.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ct.byref(src),None,ct.byref(extra),None,None,1,ct.byref(output)):
        raise OSError("Windows 无法读取或保存本机密钥，请重新填写。")
    try:
        return ct.string_at(output.ptr,output.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(output.ptr))


def store(path, endpoint, key):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(transform(key.encode(),endpoint,decrypt=False))
    temp.replace(path)


def read(path, endpoint):
    return transform(path.read_bytes(),endpoint,decrypt=True).decode()

import time
import hmac
import hashlib
import struct

email = "resilradhakrishnan@gmail.com"
secret = (email + "HENNGECHALLENGE004").encode("ascii")

counter = int(time.time()) // 30
message = struct.pack(">Q", counter)

digest = hmac.new(secret, message, hashlib.sha512).digest()
offset = digest[-1] & 0x0F

code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
otp = code % (10 ** 10)

print(f"{otp:010d}")

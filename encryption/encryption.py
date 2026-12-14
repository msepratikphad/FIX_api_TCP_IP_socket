def tdes_encrypt(data, password, public_key):
    pw8 = password[:8].ljust(8, "|")
   
    key, iv = (pw8 + public_key).encode(), pw8.encode()
   
    try:
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, modes
        try:
            from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
        except ImportError:
            from cryptography.hazmat.primitives.ciphers.algorithms import TripleDES
        padder = padding.PKCS7(64).padder()
        enc = Cipher(TripleDES(key), modes.CBC(iv)).encryptor()
        return enc.update(padder.update(data) + padder.finalize()) + enc.finalize()
    except ImportError:
        from Crypto.Cipher import DES3
        from Crypto.Util.Padding import pad
        return DES3.new(key, DES3.MODE_CBC, iv).encrypt(pad(data, 8))


from . import Asn1Value

class PublicKeyInfo(Asn1Value):
    @classmethod
    def load(cls, encoded_data: bytes, strict: bool = False) -> PublicKeyInfo: ...

class PrivateKeyInfo(Asn1Value):
    @classmethod
    def load(cls, encoded_data: bytes, strict: bool = False) -> PrivateKeyInfo: ...

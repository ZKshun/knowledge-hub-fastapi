from . import Asn1Value

class Certificate(Asn1Value):
    @classmethod
    def load(cls, encoded_data: bytes, strict: bool = False) -> Certificate: ...

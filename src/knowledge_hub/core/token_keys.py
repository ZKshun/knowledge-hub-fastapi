"""Original configured-key classification; cryptography owns key parsing."""

from dataclasses import dataclass

from asn1crypto import keys, pem
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import dsa, ec, ed448, ed25519, rsa

from knowledge_hub.core.security import SecurityError
from knowledge_hub.core.text import node_utf8_string

_HMAC = ("HS256", "HS384", "HS512")
_RSA = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512")
_EC = ("ES256", "ES384", "ES512")
_CURVES = {"ES256": "secp256r1", "ES384": "secp384r1", "ES512": "secp521r1"}
_NODE_CURVES = {"ES256": "prime256v1", "ES384": "secp384r1", "ES512": "secp521r1"}


@dataclass(frozen=True)
class PssConstraints:
    hash_algorithm: str | None
    mgf_hash: str | None
    salt_length: int | None

    def validate(self, algorithm: str) -> None:
        if algorithm not in ("PS256", "PS384", "PS512"):
            raise SecurityError(
                '"alg" parameter for "rsa-pss" key type must be one of: PS256, PS384, PS512.'
            )
        bits = int(algorithm[-3:])
        if self.hash_algorithm != f"sha{bits}" or self.mgf_hash != self.hash_algorithm:
            raise SecurityError(
                f'Invalid key for this operation, its RSA-PSS parameters do not meet the requirements of "alg" {algorithm}.'
            )
        if self.salt_length is not None and self.salt_length > bits // 8:
            raise SecurityError(
                f'Invalid key for this operation, its RSA-PSS parameter saltLength does not meet the requirements of "alg" {algorithm}.'
            )


def _algorithm_name(value: object) -> str | None:
    if not isinstance(value, dict):
        return None
    algorithm = value.get("algorithm")
    return algorithm if isinstance(algorithm, str) else None


def _pss_constraints(data: bytes) -> PssConstraints | None:
    # Cryptography intentionally serializes a loaded PSS key as unrestricted RSA.
    # Read the original algorithm identifier, never re-encoded key material.
    label, _, der = pem.unarmor(data)
    if label == "PUBLIC KEY":
        identifier = keys.PublicKeyInfo.load(der)["algorithm"].native
    elif label == "PRIVATE KEY":
        identifier = keys.PrivateKeyInfo.load(der)["private_key_algorithm"].native
    elif label in ("CERTIFICATE", "X509 CERTIFICATE"):
        identifier = asn1_x509.Certificate.load(der)["tbs_certificate"]["subject_public_key_info"][
            "algorithm"
        ].native
    else:
        return None
    if not isinstance(identifier, dict) or identifier.get("algorithm") != "rsassa_pss":
        return None
    parameters = identifier.get("parameters")
    if not isinstance(parameters, dict):
        return PssConstraints(None, None, None)
    mask = parameters.get("mask_gen_algorithm")
    mgf = _algorithm_name(mask.get("parameters")) if isinstance(mask, dict) else None
    salt = parameters.get("salt_length")
    return PssConstraints(
        _algorithm_name(parameters.get("hash_algorithm")),
        mgf,
        salt if isinstance(salt, int) else None,
    )


def secret_bytes(value: object, *, signing: bool) -> bytes:
    if isinstance(value, str):
        return node_utf8_string(value).encode("utf-8")
    if isinstance(value, bytes):
        return value
    label = "secretOrPrivateKey" if signing else "secretOrPublicKey"
    raise SecurityError(
        f"{label} is not valid key material", name="Error" if signing else "JsonWebTokenError"
    )


def signing_secret(value: object) -> bytes:
    data = secret_bytes(value, signing=True)
    try:
        serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError):
        return data
    raise SecurityError("secretOrPrivateKey must be a symmetric key when using HS256")


def _public_key(data: bytes) -> object:
    try:
        return serialization.load_pem_public_key(data)
    except ValueError:
        pass
    try:
        return serialization.load_pem_private_key(data, password=None).public_key()
    except (ValueError, TypeError):
        pass
    try:
        return x509.load_pem_x509_certificate(data).public_key()
    except ValueError:
        return data


@dataclass(frozen=True)
class VerificationKey:
    value: object
    algorithms: tuple[str, ...]
    pss: PssConstraints | None = None

    def validate(self, algorithm: object) -> str:
        if not isinstance(algorithm, str) or algorithm not in self.algorithms:
            raise SecurityError("invalid algorithm", name="JsonWebTokenError")
        if self.pss is not None:
            self.pss.validate(algorithm)
        if isinstance(self.value, ec.EllipticCurvePublicKey):
            if self.value.curve.name != _CURVES[algorithm]:
                raise SecurityError(
                    f'"alg" parameter "{algorithm}" requires curve "{_NODE_CURVES[algorithm]}".'
                )
        elif not isinstance(self.value, bytes | rsa.RSAPublicKey):
            types = (
                (dsa.DSAPublicKey, "dsa"),
                (ed25519.Ed25519PublicKey, "ed25519"),
                (ed448.Ed448PublicKey, "ed448"),
            )
            kind = next((name for cls, name in types if isinstance(self.value, cls)), "unknown")
            raise SecurityError(f'Unknown key type "{kind}".')
        return algorithm


def verification_key(value: object) -> VerificationKey:
    data = secret_bytes(value, signing=False)
    key = _public_key(data)
    algorithms = (
        _HMAC
        if isinstance(key, bytes)
        else _EC
        if isinstance(key, ec.EllipticCurvePublicKey)
        else _RSA
    )
    constraints = _pss_constraints(data) if isinstance(key, rsa.RSAPublicKey) else None
    return VerificationKey(key, algorithms, constraints)

class ColorType: ...
class AlphaType: ...
class EncodedImageFormat: ...

kRGBA_8888_ColorType: ColorType
kUnpremul_AlphaType: AlphaType
kPNG: EncodedImageFormat

class ColorSpace:
    @staticmethod
    def MakeSRGB() -> ColorSpace: ...

class Data:
    def __bytes__(self) -> bytes: ...

class Image:
    @staticmethod
    def frombytes(
        array: bytes,
        dimensions: tuple[int, int],
        colorType: ColorType,
        alphaType: AlphaType,
        colorSpace: ColorSpace,
    ) -> Image | None: ...
    def encodeToData(self, encodedImageFormat: EncodedImageFormat, quality: int) -> Data | None: ...

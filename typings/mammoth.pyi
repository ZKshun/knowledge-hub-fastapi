from contextlib import AbstractContextManager
from typing import BinaryIO, Protocol

class Result[T]:
    value: T

class ZipReader(Protocol):
    def exists(self, name: str) -> bool: ...
    def open(self, name: str) -> AbstractContextManager[BinaryIO]: ...
    def read_str(self, name: str) -> str: ...

class DocxApi(Protocol):
    def _find_part_paths(self, zip_file: ZipReader) -> object: ...
    def _part_with_body_reader(
        self,
        document_path: str | None,
        zip_file: ZipReader,
        *,
        part_paths: object,
        external_file_access: bool,
    ) -> object: ...
    def _read_notes(self, reader: object, paths: object) -> Result[object]: ...
    def _read_comments(self, reader: object, paths: object) -> Result[object]: ...
    def _read_document(
        self,
        zip_file: ZipReader,
        reader: object,
        *,
        notes: object,
        comments: object,
        part_paths: object,
    ) -> Result[object]: ...

class OptionsApi(Protocol):
    def read_options(self, options: dict[str, object]) -> Result[dict[str, object]]: ...

class ConversionApi(Protocol):
    def convert_document_element_to_html(
        self, element: object, **kwargs: object
    ) -> Result[str]: ...

class ImagesApi(Protocol):
    def data_uri(self, image: object) -> list[object]: ...

docx: DocxApi
options: OptionsApi
conversion: ConversionApi
images: ImagesApi

def convert_to_html(fileobj: BinaryIO, *, style_map: str) -> Result[str]: ...

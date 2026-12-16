from pathlib import Path
from typing import Any
from casparser import read_cas_pdf

class CasParser:

    @staticmethod
    def parse(
        pdf_path: str,
        password: str
    ) -> Any:
        if not Path(pdf_path).exists():
            raise FileNotFoundError(
                f"PDF not found: {pdf_path}"
            )
        if not password:
            raise ValueError(
                "Statement password is required."
            )
        result = read_cas_pdf(
            pdf_path,
            password=password
        )

        return result
"""Parse one uploaded PDF in a process isolated from the MATLAB app process."""

import json
from pathlib import Path
import sys


def main():
    from docling.document_converter import DocumentConverter

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    page_count = int(sys.argv[3])
    document = DocumentConverter().convert(str(input_path)).document
    pages = [
        document.export_to_markdown(page_no=page, image_placeholder="").strip()
        for page in range(1, page_count + 1)
    ]
    output_path.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

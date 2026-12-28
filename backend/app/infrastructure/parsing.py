from pathlib import Path

import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.error_codes import Code, ServiceError


def parse_chunks(path: Path, chunk_size: int = 900, chunk_overlap: int = 150) -> list[dict]:
    """Extract PDF page text directly and split; no OCR or layout conversion."""
    try:
        if path.suffix.lower() == ".pdf":
            with pymupdf.open(path) as pdf:
                if not pdf.is_pdf:
                    raise ServiceError(Code.DOCUMENT_PARSE_FAILED, "文件内容不是 PDF。")
                if pdf.needs_pass or pdf.metadata["encryption"]:
                    raise ServiceError(Code.DOCUMENT_PARSE_FAILED, "加密 PDF 请先解密后上传。")
                flags = pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_DEHYPHENATE
                pages = [
                    (page.number + 1, page.get_text("text", flags=flags, sort=False))
                    for page in pdf
                ]
        else:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                text = path.read_text(encoding="gb18030")
            pages = [(None, text)]
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "！", "？", ". ", " ", ""],
        )
        chunks = [
            {"page": page, "text": chunk}
            for page, text in pages
            for chunk in splitter.split_text(text)
            if chunk.strip()
        ]
    except ServiceError:
        raise
    except Exception as exc:
        raise ServiceError(
            Code.DOCUMENT_PARSE_FAILED, "文件解析失败，请检查文件是否损坏或另存为 UTF-8 文本。"
        ) from exc
    if not chunks:
        raise ServiceError(
            Code.DOCUMENT_HAS_NO_TEXT,
            "PDF 没有可提取的文字，请上传包含文本的 PDF。"
            if path.suffix.lower() == ".pdf"
            else "文件没有正文，请添加文字后重试。",
        )
    return chunks

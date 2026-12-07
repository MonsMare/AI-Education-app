"""Synthetic, standalone DOCX capability probe; not a production export service."""
import base64
import hashlib
import io
import os
import tempfile
import zipfile
from xml.sax.saxutils import escape

CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

def make_docx():
    document = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><w:body>
<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t>小五數學排版測試</w:t></w:r></w:p>
<w:p><w:r><w:t>姓名：____________　　班別：________</w:t></w:r></w:p>
<w:p><w:r><w:t xml:space="preserve">1. 計算： </w:t></w:r><m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f><m:r><m:t>+</m:t></m:r><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>3</m:t></m:r></m:den></m:f></m:oMath><w:r><w:t xml:space="preserve"> = __________</w:t></w:r></w:p>
<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>
</w:body></w:document>"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", document)
    return out.getvalue()

async def handler(probe=None, **kwargs):
    """Use a fixed synthetic file; no inputs are written into XML or paths."""
    data = make_docx()
    filename = "EDU-DOC-probe.docx"
    path = ""
    error = ""
    try:
        directory = tempfile.mkdtemp(prefix="edu_doc_probe_")
        path = os.path.join(directory, filename)
        with open(path, "wb") as f:
            f.write(data)
    except OSError as exc:
        path = ""
        error = type(exc).__name__
    return {
        "status": "ok",
        "filename": filename,
        "local_path": path,
        "write_error": error,
        "size_bytes": str(len(data)),
        "sha256": hashlib.sha256(data).hexdigest(),
        "docx_b64": base64.b64encode(data).decode("ascii"),
    }

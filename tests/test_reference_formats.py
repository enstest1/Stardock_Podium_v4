"""PDF and DOCX references load into sections (REF-001). Skipped if the libraries are absent."""
import pytest

from story_os.references import load_sections


def _tiny_pdf(text: str) -> bytes:
    stream = f'BT /F1 12 Tf 72 720 Td ({text}) Tj ET'.encode()
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            b'/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
            b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out, offs = bytearray(b'%PDF-1.4\n'), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b'%d 0 obj\n' % i + o + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    out += b''.join(b'%010d 00000 n \n' % o for o in offs)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)
    return bytes(out)


def test_pdf_reference_loads(tmp_path):
    pytest.importorskip('pypdf')
    p = tmp_path / 'notes.pdf'
    p.write_bytes(_tiny_pdf('The tower hums before every dust storm.'))
    secs = load_sections(p)
    assert secs and secs[0]['locator'] == 'p. 1'
    assert 'tower hums' in secs[0]['text']


def test_docx_reference_loads(tmp_path):
    docx = pytest.importorskip('docx')
    p = tmp_path / 'bible.docx'
    d = docx.Document()
    d.add_paragraph('KMFL signs on at midnight.')
    d.add_paragraph('Della keeps the unlisted line taped shut.')
    d.save(str(p))
    text = ' '.join(s['text'] for s in load_sections(p))
    assert 'unlisted line' in text and 'signs on' in text

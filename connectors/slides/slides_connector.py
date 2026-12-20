"""Convert Markdown to editable PowerPoint, including optional Zizai Diagrams blocks."""

from importlib.util import find_spec
from pathlib import Path
import re

if __package__:
    from .pptx_media import place_pptx_images, pptx_target, read_pptx, staged_pptx
else:
    from slides.pptx_media import place_pptx_images, pptx_target, read_pptx, staged_pptx


_CODE_FENCE = re.compile(r'^(`{3,}|~{3,})(.*)$')


def _uses_diagrams(markdown):
    fence = None
    for raw in markdown.splitlines():
        line = raw.strip()
        if match := _CODE_FENCE.match(line):
            marker = match[1]
            if fence is None:
                fence = marker
            elif marker.startswith(fence) and not match[2].strip():
                fence = None
        elif fence is None and (line.startswith((':::: graph ', '::: table ')) or line == '::: table'):
            return True
    return False


def _convert_with_diagrams(markdown, target, source_dir, style_path):
    from slides.zizai_slides.style import SlideStyle

    try:
        from zizai_diagrams import slide_bridge
    except ModuleNotFoundError as error:
        if error.name != 'zizai_diagrams':
            raise
        raise ImportError('図・表のPPTX出力には、このPython環境に Zizai Diagrams v0.7.0 を導入してください。') from error

    # The upstream bridge resolves this package by its standalone import name.
    bundled = Path(__file__).with_name('zizai_slides') / '__init__.py'
    resolved = find_spec('zizai_slides')
    if resolved is None or not resolved.origin or Path(resolved.origin).resolve() != bundled.resolve():
        raise ImportError('ZizAIに登録したスライドコネクタの同梱エンジンを読み込めません。')

    deck = slide_bridge.compile_deck(markdown, source_dir=source_dir)
    if len(deck['slides']) > 100:
        raise ValueError('スライドは100枚以内にしてください。')
    style = SlideStyle(style_path)
    layouts = slide_bridge.layout_deck(deck, style, css=style.extra_css)
    for index, layout in enumerate(layouts, 1):
        total = sum(len(layout[key]) for key in ('shapes', 'texts', 'images'))
        total += sum(len(diagram[key]) for diagram in layout['diagram_embeds']
                     for key in ('shapes', 'texts', 'images', 'connectors'))
        if total > 6000:
            raise ValueError(f'{index}枚目のオブジェクト数が多すぎます。')
    slide_bridge.export_pptx(deck, layouts, target, source_dir=str(source_dir))


def markdown_to_pptx(output_path, *, markdown_text=None, markdown_file=None, style_path=None):
    """Create a new editable PowerPoint and return its path."""
    if (markdown_text is None) == (markdown_file is None):
        raise ValueError('Markdown本文かファイルのどちらかを指定してください。')
    if markdown_text is not None and (not isinstance(markdown_text, str) or not markdown_text.strip()):
        raise ValueError('Markdown本文を入力してください。')
    target = pptx_target(output_path)
    from slides.zizai_slides import convert_text

    source_dir = Path.cwd()
    if markdown_file is not None:
        source = Path(markdown_file).expanduser().resolve()
        source_dir = source.parent
        markdown_text = source.read_text(encoding='utf-8-sig')
        if style_path is None and (adjacent_css := source.with_suffix('.css')).is_file():
            style_path = adjacent_css

    with staged_pptx(target) as staged:
        if _uses_diagrams(markdown_text):
            _convert_with_diagrams(markdown_text, staged, source_dir, style_path)
        else:
            convert_text(markdown_text, staged, mode='editable', source_dir=source_dir, style_path=style_path)

    return target.as_posix()

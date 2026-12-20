"""Read slide text and reproduce the placement of embedded pictures."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from math import isfinite
from operator import index
from pathlib import Path
import re
from shutil import copyfileobj
from tempfile import TemporaryDirectory


TEXT_COLUMNS = ('slide_number', 'shape_id', 'shape_name', 'kind', 'text', 'table_row', 'table_column')
PICTURE_COLUMNS = (
    'slide_number', 'shape_order', 'shape_id', 'shape_name', 'image_id', 'image_extension', 'image_path',
    'left_emu', 'top_emu', 'width_emu', 'height_emu', 'rotation',
    'crop_left', 'crop_top', 'crop_right', 'crop_bottom', 'flip_horizontal', 'flip_vertical',
    'group_path', 'image_bytes',
)
GROUP_OFFSETS = {'off': ('x', 'y'), 'ext': ('cx', 'cy'), 'chOff': ('x', 'y'), 'chExt': ('cx', 'cy')}
CROP_FIELDS = ('crop_left', 'crop_top', 'crop_right', 'crop_bottom')


def pptx_target(output_path):
    target = Path(output_path).expanduser().absolute()
    if target.suffix.lower() != '.pptx':
        raise ValueError('出力先の拡張子は .pptx にしてください。')
    if target.exists() or target.is_symlink():
        raise FileExistsError(f'出力先が既にあります: {target}')
    if not target.parent.is_dir():
        raise FileNotFoundError(f'出力先フォルダーがありません: {target.parent}')
    return target


@contextmanager
def staged_pptx(target):
    with TemporaryDirectory(dir=target.parent, prefix='.zizai-pptx-') as folder:
        staged = Path(folder) / 'slides.pptx'
        yield staged
        with staged.open('rb') as source:
            destination = target.open('xb')
            try:
                with destination:
                    copyfileobj(source, destination)
            except BaseException:
                target.unlink(missing_ok=True)
                raise


def _group_metadata(shape):
    transform = shape.element.grpSpPr.xfrm
    offsets = tuple(tuple(int(getattr(transform, tag).get(attribute)) for attribute in attributes)
                    for tag, attributes in GROUP_OFFSETS.items())
    return shape.shape_id, shape.name, shape.rotation, transform.flipH, transform.flipV, offsets


def _walk_shapes(shapes, group_path=()):
    from pptx.shapes.group import GroupShape

    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _walk_shapes(shape.shapes, (*group_path, _group_metadata(shape)))
        else:
            yield shape, group_path


def _text_kind(shape):
    from pptx.enum.shapes import PP_PLACEHOLDER

    if shape.is_placeholder:
        role = shape.placeholder_format.type
        if role in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE):
            return 'タイトル'
        if role == PP_PLACEHOLDER.SUBTITLE:
            return 'サブタイトル'
    if re.fullmatch(r'h1 \d+', shape.name):
        return 'タイトル'
    if re.fullmatch(r'h[2-6] \d+', shape.name):
        return '見出し'
    return 'テキスト'


def _text_records(shape, fields):
    if shape.has_table:
        for row_number, row in enumerate(shape.table.rows, 1):
            for column_number, cell in enumerate(row.cells, 1):
                if not cell.is_spanned and cell.text.strip():
                    yield dict(fields, kind='表のセル', text=cell.text.replace('\v', '\n'),
                               table_row=row_number, table_column=column_number)
    elif shape.has_text_frame and shape.text.strip():
        yield dict(fields, kind=_text_kind(shape), text=shape.text.replace('\v', '\n'))


def _picture_record(shape, fields, order, group_path):
    image = shape.image
    transform = shape.element.spPr.xfrm
    return dict(fields, shape_order=order, image_id=sha256(image.blob).hexdigest(), image_extension=image.ext,
                image_path=None, image_bytes=image.blob, left_emu=int(shape.left), top_emu=int(shape.top),
                width_emu=int(shape.width), height_emu=int(shape.height), rotation=shape.rotation,
                flip_horizontal=bool(transform is not None and transform.flipH),
                flip_vertical=bool(transform is not None and transform.flipV), group_path=group_path,
                **{field: getattr(shape, field) for field in CROP_FIELDS})


def _save_pictures(records, folder):
    paths = {}
    created = []
    try:
        for record in records:
            key = record['image_id']
            if key not in paths:
                extension = record['image_extension']
                if not re.fullmatch(r'[a-z0-9]+', extension):
                    raise ValueError('画像形式を確認してください。')
                path = folder / f"slide{record['slide_number']:02d}_picture{record['shape_id']:02d}.{extension}"
                stream = path.open('xb')
                created.append(path)
                with stream:
                    stream.write(record['image_bytes'])
                paths[key] = path.as_posix()
            record['image_path'] = paths[key]
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def read_pptx(pptx_file, *, image_folder=None):
    """Return (text_df, images_df) in slide/drawing order. Optionally save image files."""
    import pandas as pd
    from pptx import Presentation
    from pptx.shapes.picture import Picture

    source = Path(pptx_file).expanduser().resolve()
    if source.suffix.lower() != '.pptx':
        raise ValueError('入力ファイルは .pptx を指定してください。')
    folder = Path(image_folder).expanduser().resolve() if image_folder else None
    if folder is not None and not folder.is_dir():
        raise FileNotFoundError(f'画像の保存先フォルダーがありません: {folder}')

    deck = Presentation(str(source))
    text_rows, picture_rows = [], []
    images = {}
    for slide_number, slide in enumerate(deck.slides, 1):
        for order, (shape, group_path) in enumerate(_walk_shapes(slide.shapes), 1):
            fields = dict(slide_number=slide_number, shape_id=shape.shape_id, shape_name=shape.name)
            text_rows.extend(_text_records(shape, fields))
            if isinstance(shape, Picture) and shape.element.blip_rId:
                record = _picture_record(shape, fields, order, group_path)
                record['image_bytes'] = images.setdefault(record['image_id'], record['image_bytes'])
                picture_rows.append(record)
    text_df = pd.DataFrame(text_rows, columns=TEXT_COLUMNS).astype({'table_row': 'Int64', 'table_column': 'Int64'})
    if folder is not None:
        _save_pictures(picture_rows, folder)
    images_df = pd.DataFrame(picture_rows, columns=PICTURE_COLUMNS)
    images_df.attrs.update(slide_count=len(deck.slides), slide_width_emu=int(deck.slide_width),
                           slide_height_emu=int(deck.slide_height))
    return text_df, images_df


def _restore_group(group, metadata):
    _, name, rotation, flip_horizontal, flip_vertical, offsets = metadata
    group.name = name
    group.rotation = rotation
    transform = group.element.grpSpPr.xfrm
    transform.flipH, transform.flipV = flip_horizontal, flip_vertical
    for (tag, attributes), values in zip(GROUP_OFFSETS.items(), offsets, strict=True):
        for attribute, value in zip(attributes, values, strict=True):
            getattr(transform, tag).set(attribute, str(index(value)))


def _place_picture(shapes, row):
    geometry = tuple(index(row[field]) for field in ('left_emu', 'top_emu', 'width_emu', 'height_emu'))
    if min(geometry[2:]) <= 0:
        raise ValueError('画像の幅と高さは正の整数で指定してください。')
    if not all(isfinite(row[field]) for field in (*CROP_FIELDS, 'rotation')):
        raise ValueError('画像の回転とトリミングは有限の数値で指定してください。')
    blob = row.get('image_bytes')
    saved_path = row.get('image_path')
    if isinstance(blob, bytes) and blob:
        source = BytesIO(blob)
    elif isinstance(saved_path, str) and saved_path:
        source = saved_path
    else:
        raise ValueError('各行に画像データまたは画像ファイルのパスを指定してください。')
    picture = shapes.add_picture(source, *geometry)
    picture.name = row['shape_name']
    picture.rotation = row['rotation']
    for field in CROP_FIELDS:
        setattr(picture, field, row[field])
    transform = picture.element.spPr.xfrm
    transform.flipH, transform.flipV = row['flip_horizontal'], row['flip_vertical']


def place_pptx_images(data, *, output_path):
    """Create a new slide deck with picture geometry from read_pptx()."""
    import pandas as pd
    from pptx import Presentation

    target = pptx_target(output_path)
    required = set(PICTURE_COLUMNS) - {'image_bytes', 'image_path', 'image_id', 'image_extension', 'shape_id'}
    if not isinstance(data, pd.DataFrame) or not data.columns.is_unique or not required <= set(data.columns):
        raise ValueError('「PPTXから文字・画像を読み込む」で出力した画像DataFrameを指定してください。')
    try:
        count, width, height = (index(data.attrs[key]) for key in ('slide_count', 'slide_width_emu', 'slide_height_emu'))
    except (KeyError, TypeError) as error:
        raise ValueError('画像DataFrameのスライド情報がありません。PPTXを読み込み直してください。') from error
    if count < 0 or width <= 0 or height <= 0:
        raise ValueError('スライド枚数とサイズを確認してください。')

    deck = Presentation()
    deck.slide_width, deck.slide_height = width, height
    slides = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(count)]
    groups = {}
    for row in data.sort_values(['slide_number', 'shape_order'], kind='stable').to_dict('records'):
        number = index(row['slide_number'])
        if not 1 <= number <= count:
            raise ValueError('画像のスライド番号が範囲外です。')
        shapes = slides[number - 1].shapes
        key = (number,)
        for metadata in row['group_path']:
            key += (metadata[0],)
            if key not in groups:
                groups[key] = (shapes.add_group_shape(), metadata)
            shapes = groups[key][0].shapes
        _place_picture(shapes, row)
    # Adding a picture updates group extents, so restore the original transforms last.
    for group, metadata in reversed(tuple(groups.values())):
        _restore_group(group, metadata)

    with staged_pptx(target) as staged:
        deck.save(staged)
    return target.as_posix()

"""Form support for the dataintegration connector."""
from .dataintegration_codegen import GENERATION_FIELDS, generate_dataintegration as generate

FILE_PATH_GENERATIONS = ('dataintegration.replace_fields_forrenamelist',)
WORKSPACE_FILES = {
    'dataintegration.replace_fields_forrenamelist': {'file_path': ('references', 'RENAME.csv')},
}


def form_controls(form):
    from .dataintegration_codegen import INTEGRITY, TRANSFORM_FIELDS
    from .ui import Controls, IntegrityControls, TransformControls

    if form.model.generation == INTEGRITY:
        return IntegrityControls(form)
    if form.model.generation in TRANSFORM_FIELDS:
        return TransformControls(form)
    return Controls(form)

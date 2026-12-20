"""Form support for Markdown slide conversion."""
from .slides_codegen import GENERATION_FIELDS, generate_slides as generate

RESET_DEFAULTS_ON_ACTION_CHANGE = ('filename',)
WORKSPACE_FILES = {'slides.markdown_to_pptx': {'style_path': ('config', 'slides.css')}}


def form_controls(form):
    from .ui import Controls
    return Controls(form)

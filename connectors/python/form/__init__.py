"""Form support for the python connector."""
from ...connector_forms.controls import FormControls
from .python_codegen import GENERATION_FIELDS, LOOP, generate_python as generate


VERBATIM_GENERATION = {LOOP}


class LoopControls(FormControls):
    def widget(self, name, label, value):
        if name == 'mode':
            return self.form._widgets.Dropdown(description=label, value=value,
                                              options=[('回数', 'count'), ('DataFrame', 'dataframe')])
        if name == 'input_variable':
            return self.form._dataframe_picker(name, label)
        return None

    def after_render(self):
        fields = self.form.field_widgets
        mode = self.form.model.values['mode']
        fields['count'].layout.display = '' if mode == 'count' else 'none'
        fields['input_variable'].layout.display = '' if mode == 'dataframe' else 'none'

    def value_changed(self, name, value):
        if name == 'mode':
            self.after_render()

    def invalid_fields(self, fields):
        inactive = 'count' if self.form.model.values['mode'] == 'dataframe' else 'input_variable'
        return fields - {inactive}


def form_controls(form):
    return LoopControls(form) if form.model.generation == LOOP else FormControls(form)

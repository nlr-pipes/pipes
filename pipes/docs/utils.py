

def _format_default_value(value):
    """Format default value for display"""
    if value is None:
        return 'null'
    elif isinstance(value, list):
        if not value:
            return '[]'
        return f'[{", ".join(repr(v) for v in value)}]'
    elif isinstance(value, str):
        return f'"{value}"'
    elif isinstance(value, bool):
        return str(value).lower()
    elif hasattr(value, '__name__'):
        return f'<{value.__name__}>'
    return str(value)


def get_pydantic_model_schema_data(pydantic_model):
    """Extract schema info in table-friendly format"""
    json_schema = pydantic_model.model_json_schema()
    properties = json_schema.get('properties', {})
    required_fields = json_schema.get('required', [])

    # Get field defaults from model
    field_defaults = {}
    for field_name, field_info in pydantic_model.model_fields.items():
        if field_info.default is not None and field_info.default != ...:
            field_defaults[field_name] = field_info.default
        elif field_info.default_factory is not None:
            try:
                field_defaults[field_name] = field_info.default_factory()
            except:
                field_defaults[field_name] = f"<{field_info.default_factory.__name__}>"

    schema_data = []
    for name, values in properties.items():
        row = {
            'field_name': name,
            'description': values.get('description', '-'),
            'required': name in required_fields,
            'default_value': _format_default_value(field_defaults.get(name)),
        }
        schema_data.append(row)

    return schema_data


from django.urls import reverse, NoReverseMatch


def _is_orphaned(binding) -> bool:
    if binding is None:
        return False
    try:
        reverse(binding.view_name)
        return False
    except NoReverseMatch:
        return True

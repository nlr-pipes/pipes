"""Test helper: flatten FormField descriptors into the POST a rendered form submits."""

from pipes.project.helpers.entity_form import FormField


def post_from_fields(fields: list[FormField]) -> dict:
    post = {}
    for form_field in fields:
        widget = form_field.widget
        if widget == 'readonly':
            continue
        if widget == 'group':
            post.update(post_from_fields(form_field.children))
        elif widget == 'rows':
            for row in form_field.rows:
                post.update(post_from_fields(row))
        elif widget == 'checkbox':
            if form_field.value:
                post[form_field.post_name] = 'on'
        else:
            post[form_field.post_name] = form_field.display
    return post

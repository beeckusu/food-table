"""Shared create/update logic for the encyclopedia entry API endpoints."""
import json

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.text import slugify

from content.models import Encyclopedia

# Classification fields are nullable and store blanks as NULL; content fields store ''.
CLASSIFICATION_FIELDS = ('cuisine_type', 'dish_category', 'region')
CONTENT_FIELDS = ('description', 'cultural_significance', 'popular_examples', 'history')


class EntryInputError(Exception):
    """The submitted entry data is invalid; the message is safe to show to the user."""


def parse_json_object(request):
    """Parse the request body, which must be a JSON object."""
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        raise EntryInputError('Invalid JSON')
    if not isinstance(data, dict):
        raise EntryInputError('Invalid JSON')
    return data


def clean_text(data, field):
    value = data.get(field)
    if value is None:
        return ''
    if not isinstance(value, str):
        raise EntryInputError(f'{field} must be a string')
    return value.strip()


def unique_slug(name, exclude_pk=None):
    """Slugify name, appending a number if another entry already uses the slug."""
    others = Encyclopedia.objects.exclude(pk=exclude_pk)
    base_slug = slug = slugify(name)
    counter = 1
    while others.filter(slug=slug).exists():
        slug = f'{base_slug}-{counter}'
        counter += 1
    return slug


def find_entry_by_name(name):
    return Encyclopedia.objects.filter(name__iexact=name).first()


def duplicate_name_payload(name, existing):
    """Error body for a taken name. Carries the entry so callers can link to it instead."""
    return {
        'error': f'An encyclopedia entry with the name "{name}" already exists',
        'existing_entry': {
            'id': existing.id,
            'name': existing.name,
            'slug': existing.slug,
            'is_placeholder': existing.is_placeholder,
        },
    }


def validate_and_save(entry):
    try:
        # created_by is NULL for imported entries and those whose creator was deleted,
        # but isn't blank=True, so validating it would make them uneditable.
        entry.full_clean(exclude=['created_by'])
        entry.save()
    except ValidationError as e:
        raise EntryInputError('; '.join(e.messages))


def _parse_id(value, error):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise EntryInputError(error)


def _get_parent(parent_id):
    if parent_id in (None, ''):
        return None
    error = 'Invalid parent entry'
    parent = Encyclopedia.objects.filter(pk=_parse_id(parent_id, error)).first()
    if parent is None:
        raise EntryInputError(error)
    return parent


def _get_similar_dishes(ids):
    if not isinstance(ids, list):
        raise EntryInputError('similar_dishes_ids must be a list')
    error = 'One or more similar dish IDs are invalid'
    ids = {_parse_id(value, error) for value in ids}
    similar = list(Encyclopedia.objects.filter(pk__in=ids))
    if len(similar) != len(ids):
        raise EntryInputError(error)
    return similar


@transaction.atomic
def save_entry(entry, data):
    """
    Apply data to entry (new or existing) and save it, all or nothing.

    Only keys present in data are touched, so this serves both create and partial
    update. Raises EntryInputError if anything is invalid.
    """
    if 'name' in data or entry.pk is None:
        name = clean_text(data, 'name')
        if not name:
            raise EntryInputError('Name is required')
        if name != entry.name:
            entry.name = name
            entry.slug = unique_slug(name, exclude_pk=entry.pk)

    for field in CONTENT_FIELDS:
        if field in data:
            setattr(entry, field, clean_text(data, field))
    for field in CLASSIFICATION_FIELDS:
        if field in data:
            setattr(entry, field, clean_text(data, field) or None)

    # Adding a description is what turns a placeholder into a full entry.
    if entry.description:
        entry.is_placeholder = False
    elif not entry.is_placeholder:
        raise EntryInputError('Description is required')

    if 'parent_id' in data:
        entry.parent = _get_parent(data['parent_id'])

    validate_and_save(entry)

    if 'similar_dishes_ids' in data:
        entry.similar_dishes.set(_get_similar_dishes(data['similar_dishes_ids']))

    return entry

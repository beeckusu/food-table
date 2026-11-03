from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction

from content.models import Encyclopedia, Image


# Fields copied from the source only when the target's value is blank, so a merge
# fills gaps without overwriting anything already written on the surviving entry.
FILL_IF_BLANK_FIELDS = [
    'description',
    'history',
    'cultural_significance',
    'popular_examples',
    'cuisine_type',
    'dish_category',
    'region',
]


def merge_encyclopedia_entries(source, target):
    """
    Fold a duplicate encyclopedia entry (source) into target, then delete source.

    Everything that points at source is re-pointed at target: menu items, wishlist
    dishes, recipes, child entries, images, tags and similar-dish links. Target keeps
    its own content; blank fields on target are filled from source.
    """
    if source.pk == target.pk:
        raise ValidationError('Cannot merge an entry into itself.')

    with transaction.atomic():
        source.menu_items.all().update(encyclopedia_entry=target)
        source.restaurant_dishes.all().update(encyclopedia_entry=target)
        source.recipes.all().update(encyclopedia_entry=target)

        # If target sits anywhere under source, lift it to source's parent first so
        # moving source's children onto target can't make target its own ancestor.
        # Otherwise adopt source's parent when target has none, unless that parent
        # is target or one of target's descendants.
        source_ancestor_ids = {a.pk for a in source.get_ancestors()}
        if source.pk in {a.pk for a in target.get_ancestors()}:
            target.parent_id = source.parent_id
        elif target.parent_id is None and source.parent_id and target.pk not in source_ancestor_ids:
            target.parent_id = source.parent_id
        source.children.exclude(pk=target.pk).update(parent=target)

        ct = ContentType.objects.get_for_model(Encyclopedia)
        Image.objects.filter(content_type=ct, object_id=source.pk).update(object_id=target.pk)

        target_tags = set(target.encyclopedia_tags.values_list('tag', flat=True))
        for tag in source.encyclopedia_tags.all():
            if tag.tag not in target_tags:
                tag.encyclopedia = target
                tag.save()
                target_tags.add(tag.tag)

        similar = source.similar_dishes.exclude(pk__in=[source.pk, target.pk])
        target.similar_dishes.add(*similar)

        for field in FILL_IF_BLANK_FIELDS:
            if not getattr(target, field) and getattr(source, field):
                setattr(target, field, getattr(source, field))
        if target.is_placeholder and not source.is_placeholder:
            target.is_placeholder = False

        source.delete()
        target.save()

    return target

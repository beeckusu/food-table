from django.db import transaction


def delete_encyclopedia_entry(entry):
    """
    Permanently delete an encyclopedia entry and return its former parent (or None).

    Menu items, wishlist dishes and recipes linked to the entry are unlinked (their FKs
    are SET_NULL), not deleted. Child entries move up to the deleted entry's parent so
    they keep their place in the hierarchy instead of becoming top-level. Versions,
    tags and images belonging to the entry are deleted with it.
    """
    parent = entry.parent
    with transaction.atomic():
        entry.children.update(parent=parent)
        entry.delete()
    return parent

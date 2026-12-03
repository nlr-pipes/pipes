from django.contrib.auth.models import AnonymousUser
from rest_framework import serializers
from pipes.catalog.helpers.visibility import can_see_pending, live_items
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


def _absolute_logo_url(serializer, field_file) -> str | None:
    """URL of a stored logo image, absolute when a request is in context."""
    if not field_file:
        return None
    url = field_file.url
    request = serializer.context.get('request')
    if request is not None and url.startswith('/'):
        return request.build_absolute_uri(url)
    return url


class CatalogGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = CatalogGroup
        fields = ['id', 'name', 'description', 'order']


class CatalogListSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField(
        help_text='URL of the catalog logo image hosted by PIPES; null when none is set.')

    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at', 'logo']

    def get_logo(self, obj) -> str | None:
        """URL of the catalog logo image hosted by PIPES; null when none is set."""
        return _absolute_logo_url(self, obj.logo)


class CatalogDetailSerializer(serializers.ModelSerializer):
    groups = CatalogGroupSerializer(many=True, read_only=True)
    item_count = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField(
        help_text='URL of the catalog logo image hosted by PIPES; null when none is set.')

    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at', 'logo',
                  'item_count', 'groups']

    def get_logo(self, obj) -> str | None:
        """URL of the catalog logo image hosted by PIPES; null when none is set."""
        return _absolute_logo_url(self, obj.logo)

    def get_item_count(self, obj) -> int:
        """Live copies the caller can see; status-only rows are not counted."""
        request = self.context.get('request')
        user = getattr(request, 'user', None) or AnonymousUser()
        return live_items(user, catalog=obj).count()


class _CatalogRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Catalog
        fields = ['id', 'name']


class CatalogItemSlimSerializer(serializers.ModelSerializer):
    """One per-catalog copy. Reads `live_metadata` only; pending content is never exposed."""
    catalog = _CatalogRefSerializer(read_only=True)
    kind = serializers.CharField(source='entity.kind')
    family = serializers.CharField(source='entity.family')
    name = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    has_pending_update = serializers.SerializerMethodField()
    logo = serializers.SerializerMethodField(
        help_text='URL of the logo image stored and hosted by PIPES for this live copy; '
                  'null without a live copy or logo. Not the metadata `logo_url` (the remote source).')

    class Meta:
        model = CatalogItem
        fields = ['id', 'catalog', 'kind', 'family', 'name', 'description', 'status',
                  'approved_public', 'has_pending_update', 'created_at', 'logo']

    def get_logo(self, obj) -> str | None:
        """URL of the logo image stored and hosted by PIPES for this live copy
        (the pending logo is never exposed); not the metadata `logo_url`."""
        return _absolute_logo_url(self, obj.live_logo)

    def get_name(self, obj) -> str:
        return (obj.live_metadata or {}).get('name') or obj.entity.name

    def get_description(self, obj) -> str:
        return (obj.live_metadata or {}).get('description', '')

    def get_has_pending_update(self, obj) -> bool:
        return obj.has_pending and obj.has_live


class CatalogItemFullSerializer(CatalogItemSlimSerializer):
    group = CatalogGroupSerializer(read_only=True)
    metadata = serializers.JSONField(source='live_metadata', read_only=True)
    note = serializers.SerializerMethodField()

    class Meta(CatalogItemSlimSerializer.Meta):
        fields = CatalogItemSlimSerializer.Meta.fields + ['note', 'group', 'metadata']

    def get_note(self, obj) -> str | None:
        """History names curators and holds comments, so it is returned only to
        a caller who passes `can_see_pending` for the item (ADR 0029 §11,
        Ruling F1); anyone else, and serializer use without a request, gets null."""
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if not getattr(user, 'is_authenticated', False):
            return None
        # can_see_pending depends only on the item's catalog and curate scope
        # (its group), so a list resolves it once per (catalog, group).
        cache = self.__dict__.setdefault('_see_pending_cache', {})
        key = (obj.catalog_id, obj.group_id)
        if key not in cache:
            cache[key] = can_see_pending(user, obj)
        return obj.note if cache[key] else None

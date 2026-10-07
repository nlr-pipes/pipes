from rest_framework import serializers
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


class CatalogGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = CatalogGroup
        fields = ['id', 'name', 'description', 'order']


class CatalogListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at']


class CatalogDetailSerializer(serializers.ModelSerializer):
    groups = CatalogGroupSerializer(many=True, read_only=True)
    item_count = serializers.SerializerMethodField()

    class Meta:
        model = Catalog
        fields = ['id', 'name', 'description', 'is_public', 'created_at', 'item_count', 'groups']

    def get_item_count(self, obj):
        return obj.items.count()



class _CatalogRefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Catalog
        fields = ['id', 'name']


class CatalogItemSlimSerializer(serializers.ModelSerializer):
    kind = serializers.CharField(source='entity.kind')
    family = serializers.CharField(source='entity.family')
    name = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()

    class Meta:
        model = CatalogItem
        fields = ['id', 'kind', 'family', 'name', 'description', 'status', 'created_at']

    def get_name(self, obj):
        return obj.entity_version.metadata.get('name', '')

    def get_description(self, obj):
        return obj.entity_version.metadata.get('description', '')


class CatalogItemFullSerializer(CatalogItemSlimSerializer):
    catalogs = _CatalogRefSerializer(many=True, read_only=True)
    metadata = serializers.SerializerMethodField()

    class Meta(CatalogItemSlimSerializer.Meta):
        fields = CatalogItemSlimSerializer.Meta.fields + ['note', 'catalogs', 'metadata']

    def get_metadata(self, obj):
        return obj.entity_version.metadata

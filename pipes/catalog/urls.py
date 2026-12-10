from django.contrib.auth.decorators import login_required
from django.urls import path
from django.views.decorators.http import require_POST

from .apis import CatalogItemListAPI, CatalogItemDetailAPI, CatalogListAPI, CatalogDetailAPI, CatalogItemsAPI, CatalogGroupsAPI
from .views import (
    MyCatalogView,
    CatalogListView,
    CatalogCreateView,
    CatalogDetailView,
    CatalogItemLogoView,
    CatalogLogoView,
    CatalogMasterLogoView,
    CatalogUpdateView,
    CatalogAccessGroupAddView,
    CatalogAccessGroupRevokeView,
    CatalogGroupAccessGroupAddView,
    CatalogGroupAccessGroupRevokeView,
    CatalogCollaboratorCreateView,
    CatalogCollaboratorMemberView,
    CatalogCollaboratorInvitationView,
    CatalogGroupCollaboratorCreateView,
    CatalogGroupCollaboratorMemberView,
    CatalogGroupCollaboratorInvitationView,
    CatalogUngroupedAccessGroupAddView,
    CatalogUngroupedAccessGroupRevokeView,
    CatalogUngroupedCollaboratorCreateView,
    CatalogUngroupedCollaboratorMemberView,
    CatalogUngroupedCollaboratorInvitationView,
    CatalogDeleteView,
    CatalogModelListView,
    CatalogItemDetailView,
    CatalogMasterDetailView,
    CatalogMasterEditView,
    CatalogMasterDeleteView,
    CatalogMasterSubmitToCatalogView,
    CatalogDatasetListView,
    CatalogBrowseView,
    CatalogExamplesView,
    CatalogItemActionView,
    CatalogItemAddView,
    CatalogItemRemoveView,
    CatalogItemRestoreView,
    CatalogItemMoveGroupView,
    CatalogLegacyRedirectView,
    CatalogCommentAddView,
    CatalogCommentDeleteView,
    CatalogCommentEditView,
    CatalogGroupNotifyCuratorsPreviewView,
    CatalogGroupNotifyCuratorsSendView,
    CatalogUngroupedNotifyCuratorsPreviewView,
    CatalogUngroupedNotifyCuratorsSendView,
)


@login_required
def _catalog_collab_member_add(request, pk, gid):
    return CatalogCollaboratorMemberView().post_add_member(request, pk, gid)


@login_required
def _catalog_collab_member_remove(request, pk, gid, uid):
    return CatalogCollaboratorMemberView().post_remove_member(request, pk, gid, uid)


@login_required
def _catalog_collab_member_role(request, pk, gid, uid):
    return CatalogCollaboratorMemberView().post_update_role(request, pk, gid, uid)


@login_required
def _catalog_group_collab_member_add(request, pk, cgid, gid):
    return CatalogGroupCollaboratorMemberView().post_add_member(request, pk, cgid, gid)


@login_required
def _catalog_group_collab_member_remove(request, pk, cgid, gid, uid):
    return CatalogGroupCollaboratorMemberView().post_remove_member(request, pk, cgid, gid, uid)


@login_required
def _catalog_group_collab_member_role(request, pk, cgid, gid, uid):
    return CatalogGroupCollaboratorMemberView().post_update_role(request, pk, cgid, gid, uid)


@login_required
def _catalog_ungrouped_collab_member_add(request, pk, gid):
    return CatalogUngroupedCollaboratorMemberView().post_add_member(request, pk, gid)


@login_required
def _catalog_ungrouped_collab_member_remove(request, pk, gid, uid):
    return CatalogUngroupedCollaboratorMemberView().post_remove_member(request, pk, gid, uid)


@login_required
def _catalog_ungrouped_collab_member_role(request, pk, gid, uid):
    return CatalogUngroupedCollaboratorMemberView().post_update_role(request, pk, gid, uid)


@login_required
@require_POST
def _catalog_collab_invite_create(request, pk, gid):
    return CatalogCollaboratorInvitationView().post_create(request, pk, gid)


@login_required
@require_POST
def _catalog_collab_invite_send(request, pk, gid, invitation_pk):
    return CatalogCollaboratorInvitationView().post_send(request, pk, gid, invitation_pk)


@login_required
@require_POST
def _catalog_collab_invite_revoke(request, pk, gid, invitation_pk):
    return CatalogCollaboratorInvitationView().post_revoke(request, pk, gid, invitation_pk)


@login_required
@require_POST
def _catalog_collab_invite_update(request, pk, gid, invitation_pk):
    return CatalogCollaboratorInvitationView().post_update(request, pk, gid, invitation_pk)


@login_required
@require_POST
def _catalog_group_collab_invite_create(request, pk, cgid, gid):
    return CatalogGroupCollaboratorInvitationView().post_create(request, pk, cgid, gid)


@login_required
@require_POST
def _catalog_group_collab_invite_send(request, pk, cgid, gid, invitation_pk):
    return CatalogGroupCollaboratorInvitationView().post_send(request, pk, cgid, gid, invitation_pk)


@login_required
@require_POST
def _catalog_group_collab_invite_revoke(request, pk, cgid, gid, invitation_pk):
    return CatalogGroupCollaboratorInvitationView().post_revoke(request, pk, cgid, gid, invitation_pk)


@login_required
@require_POST
def _catalog_group_collab_invite_update(request, pk, cgid, gid, invitation_pk):
    return CatalogGroupCollaboratorInvitationView().post_update(request, pk, cgid, gid, invitation_pk)


@login_required
@require_POST
def _catalog_ungrouped_collab_invite_create(request, pk, gid):
    return CatalogUngroupedCollaboratorInvitationView().post_create(request, pk, gid)


@login_required
@require_POST
def _catalog_ungrouped_collab_invite_send(request, pk, gid, invitation_pk):
    return CatalogUngroupedCollaboratorInvitationView().post_send(request, pk, gid, invitation_pk)


@login_required
@require_POST
def _catalog_ungrouped_collab_invite_revoke(request, pk, gid, invitation_pk):
    return CatalogUngroupedCollaboratorInvitationView().post_revoke(request, pk, gid, invitation_pk)


@login_required
@require_POST
def _catalog_ungrouped_collab_invite_update(request, pk, gid, invitation_pk):
    return CatalogUngroupedCollaboratorInvitationView().post_update(request, pk, gid, invitation_pk)


urlpatterns = [
    # API endpoints
    path('api/catalog/items/', CatalogItemListAPI.as_view(), name='api_catalog_item_list'),
    path('api/catalog/items/<int:pk>/', CatalogItemDetailAPI.as_view(), name='api_catalog_item_detail'),
    path('api/catalogs/', CatalogListAPI.as_view(), name='api_catalog_list'),
    path('api/catalogs/<int:pk>/', CatalogDetailAPI.as_view(), name='api_catalog_detail'),
    path('api/catalogs/<int:pk>/items/', CatalogItemsAPI.as_view(), name='api_catalog_items'),

    # NOTE: Re-enable this endpoint when we have a use case for it.
    # path('api/catalogs/<int:pk>/groups/', CatalogGroupsAPI.as_view(), name='api_catalog_groups'),

    # Web views
    path('catalog-space/', MyCatalogView.as_view(), name='catalog_space'),
    path('catalogs/', CatalogListView.as_view(), name='catalog_list'),
    path('catalogs/create/', CatalogCreateView.as_view(), name='catalog_create'),
    path('catalogs/<int:pk>/', CatalogBrowseView.as_view(), name='catalog_browse'),
    path('catalogs/<int:pk>/manage/', CatalogDetailView.as_view(), name='catalog_detail'),
    path('catalogs/<int:pk>/datasets/', CatalogExamplesView.as_view(), name='catalog_examples'),
    path('catalogs/<int:pk>/update/', CatalogUpdateView.as_view(), name='catalog_update'),
    path('catalogs/<int:pk>/logo/', CatalogLogoView.as_view(), name='catalog_logo'),
    path('catalogs/<int:pk>/delete/', CatalogDeleteView.as_view(), name='catalog_delete'),
    path('catalogs/<int:pk>/access/add/', CatalogAccessGroupAddView.as_view(), name='catalog_access_group_add'),
    path('catalogs/<int:pk>/access/<int:gid>/revoke/', CatalogAccessGroupRevokeView.as_view(), name='catalog_access_group_revoke'),
    path('catalogs/<int:pk>/access/create/', CatalogCollaboratorCreateView.as_view(), name='catalog_access_group_create'),
    path('catalogs/<int:pk>/access/<int:gid>/members/add/', _catalog_collab_member_add, name='catalog_access_group_member_add'),
    path('catalogs/<int:pk>/access/<int:gid>/members/<int:uid>/remove/', _catalog_collab_member_remove, name='catalog_access_group_member_remove'),
    path('catalogs/<int:pk>/access/<int:gid>/members/<int:uid>/role/', _catalog_collab_member_role, name='catalog_access_group_member_role_update'),
    path('catalogs/<int:pk>/access/<int:gid>/invitations/create/', _catalog_collab_invite_create, name='catalog_access_group_invite_create'),
    path('catalogs/<int:pk>/access/<int:gid>/invitations/<int:invitation_pk>/send/', _catalog_collab_invite_send, name='catalog_access_group_invite_send'),
    path('catalogs/<int:pk>/access/<int:gid>/invitations/<int:invitation_pk>/revoke/', _catalog_collab_invite_revoke, name='catalog_access_group_invite_revoke'),
    path('catalogs/<int:pk>/access/<int:gid>/invitations/<int:invitation_pk>/update/', _catalog_collab_invite_update, name='catalog_access_group_invite_update'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/add/', CatalogGroupAccessGroupAddView.as_view(), name='catalog_group_access_group_add'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/revoke/', CatalogGroupAccessGroupRevokeView.as_view(), name='catalog_group_access_group_revoke'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/create/', CatalogGroupCollaboratorCreateView.as_view(), name='catalog_group_access_group_create'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/members/add/', _catalog_group_collab_member_add, name='catalog_group_access_group_member_add'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/members/<int:uid>/remove/', _catalog_group_collab_member_remove, name='catalog_group_access_group_member_remove'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/members/<int:uid>/role/', _catalog_group_collab_member_role, name='catalog_group_access_group_member_role_update'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/invitations/create/', _catalog_group_collab_invite_create, name='catalog_group_access_group_invite_create'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/invitations/<int:invitation_pk>/send/', _catalog_group_collab_invite_send, name='catalog_group_access_group_invite_send'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/invitations/<int:invitation_pk>/revoke/', _catalog_group_collab_invite_revoke, name='catalog_group_access_group_invite_revoke'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/invitations/<int:invitation_pk>/update/', _catalog_group_collab_invite_update, name='catalog_group_access_group_invite_update'),
    path('catalogs/<int:pk>/ungrouped/access/add/', CatalogUngroupedAccessGroupAddView.as_view(), name='catalog_ungrouped_access_group_add'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/revoke/', CatalogUngroupedAccessGroupRevokeView.as_view(), name='catalog_ungrouped_access_group_revoke'),
    path('catalogs/<int:pk>/ungrouped/access/create/', CatalogUngroupedCollaboratorCreateView.as_view(), name='catalog_ungrouped_access_group_create'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/add/', _catalog_ungrouped_collab_member_add, name='catalog_ungrouped_access_group_member_add'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/<int:uid>/remove/', _catalog_ungrouped_collab_member_remove, name='catalog_ungrouped_access_group_member_remove'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/members/<int:uid>/role/', _catalog_ungrouped_collab_member_role, name='catalog_ungrouped_access_group_member_role_update'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/invitations/create/', _catalog_ungrouped_collab_invite_create, name='catalog_ungrouped_access_group_invite_create'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/invitations/<int:invitation_pk>/send/', _catalog_ungrouped_collab_invite_send, name='catalog_ungrouped_access_group_invite_send'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/invitations/<int:invitation_pk>/revoke/', _catalog_ungrouped_collab_invite_revoke, name='catalog_ungrouped_access_group_invite_revoke'),
    path('catalogs/<int:pk>/ungrouped/access/<int:gid>/invitations/<int:invitation_pk>/update/', _catalog_ungrouped_collab_invite_update, name='catalog_ungrouped_access_group_invite_update'),

    # Catalog item views
    path('catalog/models/', CatalogModelListView.as_view(), name='mycatalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogItemDetailView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_detail'),
    path('catalog/models/<int:pk>/edit/', CatalogLegacyRedirectView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_edit'),
    path('catalog/models/master/<int:entity_pk>/', CatalogMasterDetailView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master'),
    path('catalog/models/master/<int:entity_pk>/edit/', CatalogMasterEditView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master_edit'),
    path('catalog/models/master/<int:entity_pk>/delete/', CatalogMasterDeleteView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master_delete'),
    path('catalog/models/master/<int:entity_pk>/logo/', CatalogMasterLogoView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master_logo'),
    path('catalog/models/master/<int:entity_pk>/submit/', CatalogMasterSubmitToCatalogView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master_submit'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='mycatalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogItemDetailView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/edit/', CatalogLegacyRedirectView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_edit'),
    path('catalog/datasets/master/<int:entity_pk>/', CatalogMasterDetailView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master'),
    path('catalog/datasets/master/<int:entity_pk>/edit/', CatalogMasterEditView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master_edit'),
    path('catalog/datasets/master/<int:entity_pk>/delete/', CatalogMasterDeleteView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master_delete'),
    path('catalog/datasets/master/<int:entity_pk>/logo/', CatalogMasterLogoView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master_logo'),
    path('catalog/datasets/master/<int:entity_pk>/submit/', CatalogMasterSubmitToCatalogView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master_submit'),

    # Catalog comment views
    path('catalogs/<int:pk>/comments/add/', CatalogCommentAddView.as_view(), name='catalog_comment_add'),
    path('catalogs/comments/<int:comment_pk>/delete/', CatalogCommentDeleteView.as_view(), name='catalog_comment_delete'),
    path('catalogs/comments/<int:comment_pk>/edit/', CatalogCommentEditView.as_view(), name='catalog_comment_edit'),

    # Curation (ADR 0020, ADR 0021)
    path('catalogs/<int:catalog_pk>/items/<int:pk>/curate/', CatalogLegacyRedirectView.as_view(), name='catalog_item_curate'),
    path('catalogs/<int:pk>/items/add/', CatalogItemAddView.as_view(), name='catalog_item_add'),
    path('catalogs/<int:pk>/items/<int:item_pk>/remove/', CatalogItemRemoveView.as_view(), name='catalog_item_remove'),
    path('catalogs/<int:pk>/items/<int:item_pk>/restore/', CatalogItemRestoreView.as_view(), name='catalog_item_restore'),
    path('catalogs/<int:pk>/items/<int:item_pk>/move-group/', CatalogItemMoveGroupView.as_view(), name='catalog_item_move_group'),
    path('catalog/items/<int:pk>/logo/', CatalogItemLogoView.as_view(), name='catalog_item_logo'),
    path('catalog/items/<int:pk>/action/', CatalogItemActionView.as_view(), name='catalog_item_action'),
    path('catalogs/<int:pk>/groups/<int:cgid>/notify-curators/preview/', CatalogGroupNotifyCuratorsPreviewView.as_view(), name='catalog_group_notify_curators_preview'),
    path('catalogs/<int:pk>/groups/<int:cgid>/notify-curators/send/', CatalogGroupNotifyCuratorsSendView.as_view(), name='catalog_group_notify_curators_send'),
    path('catalogs/<int:pk>/ungrouped/notify-curators/preview/', CatalogUngroupedNotifyCuratorsPreviewView.as_view(), name='catalog_ungrouped_notify_curators_preview'),
    path('catalogs/<int:pk>/ungrouped/notify-curators/send/', CatalogUngroupedNotifyCuratorsSendView.as_view(), name='catalog_ungrouped_notify_curators_send'),
]

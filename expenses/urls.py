from django.urls import path

from . import views

urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),

    path('groups/<int:pk>/expenses/load-more/', views.GroupExpenseLoadMoreView.as_view(), name='group_expenses_load_more'),

    path('groups/', views.GroupListView.as_view(), name='group_list'),
    path('groups/new/', views.GroupCreateView.as_view(), name='group_create'),
    path('groups/<int:pk>/', views.GroupDetailView.as_view(), name='group_detail'),
    path('groups/<int:pk>/other-details/', views.GroupDetailsExtendedView.as_view(), name='group_other_details'),
    path('groups/<int:pk>/archive/', views.GroupArchiveToggleView.as_view(), name='group_archive_toggle'),
    path('ajax/load-expenses/', views.load_user_expenses, name='ajax_load_expenses'),
    path('groups/<int:pk>/members/add/', views.AddMemberView.as_view(), name='add_member'),
    path('groups/<int:pk>/members/<int:user_id>/remove/', views.RemoveMemberView.as_view(), name='remove_member'),

    path('groups/<int:group_pk>/expenses/new/', views.ExpenseCreateView.as_view(), name='expense_create'),
    path('groups/<int:group_pk>/expenses/<int:pk>/', views.ExpenseDetailView.as_view(), name='expense_detail'),
    path('groups/<int:group_pk>/expenses/<int:pk>/edit/', views.ExpenseUpdateView.as_view(), name='expense_update'),
    path('groups/<int:group_pk>/expenses/<int:pk>/delete/', views.ExpenseDeleteView.as_view(), name='expense_delete'),
    path('expenses/select-group/', views.ExpenseGroupSelectView.as_view(), name='expense_group_select'),
    

    path('groups/<int:group_pk>/settle/', views.SettlementCreateView.as_view(), name='settlement_create'),
    path('groups/<int:group_pk>/settle/<int:pk>/delete/', views.SettlementDeleteView.as_view(), name='settlement_delete'),
    
    path('invite/', views.InviteFriendView.as_view(), name='invite_friend'),
    path('join/<str:code>/', views.AcceptInvitationSignUpView.as_view(), name='accept_invitation'),

    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('friends/<int:pk>/', views.FriendProfileView.as_view(), name='friend_profile'),
    
    path('admin-tools/create-friend/', views.admin_create_friend, name='admin_create_friend'),
    path('friends/', views.ManageFriendsView.as_view(), name='manage_friends'),
    path('friends/remove/<int:friend_pk>/', views.RemoveFriendView.as_view(), name='remove_friend'),
]

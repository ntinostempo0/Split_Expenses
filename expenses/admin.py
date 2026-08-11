from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth import get_user_model
from django.db.models import Sum, Count

from .models import (
    ActivityLog, Expense, ExpenseSplit, FriendGroup, Membership,
    Profile, Settlement, Invitation, Friendship
)

User = get_user_model()

# ---------------------------------------------------------------------------
# Inlines
# ---------------------------------------------------------------------------

class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 1
    autocomplete_fields = ['user']


class ExpenseSplitInline(admin.TabularInline):
    model = ExpenseSplit
    extra = 0
    autocomplete_fields = ['user']


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    extra = 0
    readonly_fields = ['name_with_dot_display']

    def name_with_dot_display(self, obj):
        return obj.name_with_dot
    name_with_dot_display.short_description = 'Preview Display Name'


# ---------------------------------------------------------------------------
# Model Admins
# ---------------------------------------------------------------------------

@admin.register(FriendGroup)
class FriendGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_by', 'member_count', 'total_expenses_display', 'currency', 'is_archived', 'created_at')
    list_filter = ('is_archived', 'created_at', 'currency')
    search_fields = ('name', 'description', 'created_by__username')
    inlines = [MembershipInline]
    readonly_fields = ('created_at',)
    autocomplete_fields = ['created_by']

    def get_queryset(self, request):
        """Annotate member count and optimize queries to avoid N+1 issues."""
        queryset = super().get_queryset(request)
        queryset = queryset.select_related('created_by').annotate(
            _member_count=Count('members', distinct=True)
        )
        return queryset

    def member_count(self, obj):
        return obj._member_count
    member_count.short_description = 'Members'
    member_count.admin_order_field = '_member_count'

    def total_expenses_display(self, obj):
        return obj.total_expenses()
    total_expenses_display.short_description = 'Total Expenses'


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'group', 'is_group_admin', 'joined_at')
    list_filter = ('is_group_admin', 'group')
    search_fields = ('user__username', 'group__name', 'user__email')
    autocomplete_fields = ['user', 'group']


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('description', 'group', 'amount', 'paid_by', 'split_type', 'date', 'is_balanced')
    list_filter = ('split_type', 'group', 'date')
    search_fields = ('description', 'notes', 'paid_by__username', 'group__name')
    autocomplete_fields = ['group', 'paid_by', 'created_by']
    inlines = [ExpenseSplitInline]
    date_hierarchy = 'date'
    readonly_fields = ('created_at', 'updated_at')

    def is_balanced(self, obj):
        return obj.is_balanced()
    is_balanced.boolean = True
    is_balanced.short_description = 'Balanced?'


@admin.register(ExpenseSplit)
class ExpenseSplitAdmin(admin.ModelAdmin):
    list_display = ('expense', 'user', 'share_amount', 'percentage', 'shares')
    search_fields = ('expense__description', 'user__username')
    autocomplete_fields = ['expense', 'user']


@admin.register(Settlement)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ('group', 'paid_by', 'paid_to', 'amount', 'date')
    list_filter = ('group', 'date')
    search_fields = ('paid_by__username', 'paid_to__username', 'group__name', 'note')
    autocomplete_fields = ['group', 'paid_by', 'paid_to', 'created_by']
    date_hierarchy = 'date'


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ('email', 'code', 'created_by', 'created_at', 'expires_at', 'is_used', 'user')
    list_filter = ('is_used', 'created_at', 'expires_at')
    search_fields = ('email', 'code', 'created_by__username', 'user__username')
    autocomplete_fields = ['created_by', 'user']
    readonly_fields = ('created_at',)


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ('user1', 'user2', 'created_at')
    search_fields = ('user1__username', 'user2__username', 'user1__email', 'user2__email')
    autocomplete_fields = ['user1', 'user2']
    readonly_fields = ('created_at',)


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ('group', 'actor', 'message', 'created_at')
    list_filter = ('group', 'created_at')
    search_fields = ('message', 'actor__username', 'group__name')
    autocomplete_fields = ['group', 'actor']
    readonly_fields = ('created_at',)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('name_with_dot_display', 'user', 'nickname', 'avatar_color', 'created_at')
    search_fields = ('user__username', 'nickname', 'user__email')
    autocomplete_fields = ['user']
    readonly_fields = ('created_at',)

    def name_with_dot_display(self, obj):
        return obj.name_with_dot
    name_with_dot_display.short_description = 'User Visual'


# ---------------------------------------------------------------------------
# Core User Admin Modification
# ---------------------------------------------------------------------------

class UserAdmin(BaseUserAdmin):
    inlines = [ProfileInline]
    list_display = ('username', 'email', 'first_name', 'last_name', 'is_active', 'is_staff', 'date_joined')
    list_filter = ('is_active', 'is_staff', 'is_superuser', 'groups')
    search_fields = ('username', 'first_name', 'last_name', 'email')
    ordering = ('-date_joined',)


admin.site.unregister(User)
admin.site.register(User, UserAdmin)

# Admin Branding overrides
admin.site.site_header = 'SplitEase Administration'
admin.site.site_title = 'SplitEase Admin'
admin.site.index_title = 'Manage friends, groups & expenses'
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.http import HttpResponse
from django.core.mail import send_mail
import secrets
from django.conf import settings
from django.utils import timezone
from django.contrib.auth import login
from django.db.models import Q, Max, F
from django.db.models.functions import Coalesce
from django.core.paginator import Paginator, EmptyPage
from django.views.generic import (
    CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView, View,
)
import datetime

from .forms import (
    AddFriendForm, AdminCreateFriendForm, ExpenseForm, FriendGroupForm,
    ProfileForm, SettlementForm, AddMultipleMembersForm,
    SendInvitationForm, InvitationSignUpForm
)
from .models import (
    ActivityLog, Expense, ExpenseSplit, FriendGroup, Membership, Profile,
    Settlement, money, Invitation, Friendship
)

from webpush import send_user_notification  # FIX: Importing user-level dispatcher instead

def broadcast_expense_notification(expense, participants, actor, change_type="created"):
    group_name = expense.group.name
    
    # Get display name of the person performing the action
    actor_name = actor.profile.display_name if hasattr(actor, 'profile') else actor.username
    
    if change_type == "created":
        title = f"New Expense in {group_name}"
        body = f"{actor_name} added '{expense.description}' ({expense.amount})."
    elif change_type == "modified":
        title = f"Expense Updated in {group_name}"
        body = f"'{expense.description}' was modified by {actor_name}."
    else:  # "deleted"
        title = f"Expense Deleted in {group_name}"
        body = f"'{expense.description}' ({expense.amount}) was deleted by {actor_name}."

    for user in participants:
        # Exclude the user who actually triggered the action
        if user == actor:
            continue
            
        payload = {
            "head": title,
            "body": body,
            "icon": "/static/images/favicon.png",
            "url": f"/groups/{expense.group.pk}/"
        }
        
        send_user_notification(user=user, payload=payload, ttl=1000)
        
        
User = get_user_model()

# ---------------------------------------------------------------------------
# Access-control mixins
# ---------------------------------------------------------------------------
class GroupMemberRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restrict a view to users who are members of the FriendGroup found
    via the `pk` or `group_pk` URL kwarg."""
    raise_exception = True

    def get_group(self):
        pk = self.kwargs.get('group_pk') or self.kwargs.get('pk')
        return get_object_or_404(FriendGroup, pk=pk)

    def test_func(self):
        self.group = self.get_group()
        return self.group.is_member(self.request.user)


class GroupAdminRequiredMixin(GroupMemberRequiredMixin):
    """Restrict a view to users who are admins of the given FriendGroup,
    OR Django staff/superusers (who can manage anything)."""

    def test_func(self):
        ok = super().test_func()
        if not ok:
            return False
        return self.group.is_admin(self.request.user) or self.request.user.is_staff


def staff_required(user):
    return user.is_active and user.is_staff


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'expenses/dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        groups = FriendGroup.objects.filter(
    members=user, 
    is_archived=False
).annotate(
    # 1. Grab the latest expense date for each group. 
    # (Replace 'expenses__date' with your actual related name/field if different, e.g., 'expense__created_at')
    last_activity=Max('expenses__date')
).order_by(
    # 2. Sort by last_activity descending (latest first).
    # F(nulls_last=True) ensures groups with NO expenses end up at the bottom instead of the top.
    F('last_activity').desc(nulls_last=True),
    # 3. Secondary sort by name if two groups have identical or no activity
    'name'
)

        group_rows = []
        total_owed_to_me = Decimal('0.00')
        total_i_owe = Decimal('0.00')
        users_owe_me = {}  # {user: total_amount}
        i_owe_users = {}   # {user: total_amount}

        for group in groups:
            balance = group.user_balance(user)
            if balance > 0:
                total_owed_to_me += balance
            elif balance < 0:
                total_i_owe += -balance
            group_rows.append({'group': group, 'balance': balance})

            # Build per-user breakdown across all groups
            balances = group.get_balances()
            for other_user, user_balance in balances.items():
                if other_user == user:
                    continue
                # If other_user has negative balance, they owe me
                if user_balance < 0:
                    users_owe_me[other_user] = users_owe_me.get(other_user, Decimal('0.00')) + -user_balance
                # If other_user has positive balance, I owe them
                elif user_balance > 0:
                    i_owe_users[other_user] = i_owe_users.get(other_user, Decimal('0.00')) + user_balance

        # Convert to sorted lists with money formatting
        users_owe_me_rows = sorted(
            [{'user': u, 'amount': money(amt)} for u, amt in users_owe_me.items()],
            key=lambda x: float(x['amount']),
            reverse=True
        )
        i_owe_users_rows = sorted(
            [{'user': u, 'amount': money(amt)} for u, amt in i_owe_users.items()],
            key=lambda x: float(x['amount']),
            reverse=True
        )

        recent_expenses = Expense.objects.filter(group__in=groups).select_related(
            'group', 'paid_by'
        ).order_by('-created_at')[:8]

        ctx.update({
            'group_rows': group_rows,
            'recent_expenses': recent_expenses,
            'users_owe_me': users_owe_me_rows,
            'i_owe_users': i_owe_users_rows,
        })
        return ctx


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------
class GroupListView(LoginRequiredMixin, ListView):
    template_name = 'expenses/group_list.html'
    context_object_name = 'groups'

    def get_queryset(self):
        # get the 'archived' query parameter from the request
        archived_param = self.request.GET.get('show_archived', 'no_param').lower()
        if archived_param not in ['true', 'false']:
            return FriendGroup.objects.filter(
                members=self.request.user,
            ).annotate(
                # Matches dashboard exactly
                last_activity=Max('expenses__date')
            ).order_by(
                'is_archived',  # Keep active groups on top, archived groups on bottom
                F('last_activity').desc(nulls_last=True),  # Matches dashboard's order syntax
                'name'  # Tie-breaker alphabetization
            )
        else:
            return FriendGroup.objects.filter(
                members=self.request.user,
                is_archived=(archived_param == 'true')
            ).annotate(
                # Matches dashboard exactly
                last_activity=Max('expenses__date')
            ).order_by(
                'is_archived',  # Keep active groups on top, archived groups on bottom
                F('last_activity').desc(nulls_last=True),  # Matches dashboard's order syntax
                'name'  # Tie-breaker alphabetization
            )


class ExpenseGroupSelectView(LoginRequiredMixin, ListView):
    template_name = 'expenses/expense_group_select.html'
    context_object_name = 'groups'

    def get_queryset(self):
        # Shows non-archived groups sorted by latest activity
        return FriendGroup.objects.filter(
            members=self.request.user,
            is_archived=False
        ).annotate(
            last_activity=Max('expenses__date')
        ).order_by(
            F('last_activity').desc(nulls_last=True),
            'name'
        )


class GroupCreateView(LoginRequiredMixin, CreateView):
    model = FriendGroup
    form_class = FriendGroupForm
    template_name = 'expenses/group_form.html'

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        Membership.objects.create(group=self.object, user=self.request.user, is_group_admin=True)
        ActivityLog.objects.create(
            group=self.object, actor=self.request.user,
            message=f'{self.request.user.get_username()} created the group.'
        )
        messages.success(self.request, f'Group "{self.object.name}" created!')
        return response

    def get_success_url(self):
        return reverse('group_detail', kwargs={'pk': self.object.pk})



class GroupExpenseLoadMoreView(GroupMemberRequiredMixin, ListView):
    model = Expense
    template_name = 'expenses/_expense_list_items.html'
    context_object_name = 'expenses'

    def get_queryset(self):
        self.group = FriendGroup.objects.get(pk=self.kwargs['pk'])
        return self.group.expenses.select_related('paid_by').prefetch_related('splits').order_by('-updated_at')

    def get(self, request, *args, **kwargs):
        # FIX: Assign the queryset to self.object_list so ListView doesn't crash
        self.object_list = self.get_queryset()
        
        paginator = Paginator(self.object_list, 50)
        page_number = request.GET.get('page', 1)

        try:
            page_obj = paginator.page(page_number)
        except EmptyPage:
            return HttpResponse(status=204)

        if not page_obj.object_list:
            return HttpResponse(status=204)

        context = {
            'expenses': page_obj.object_list,
            'group': self.group,
            'page_obj': page_obj,
        }
        return self.render_to_response(context)
    

class GroupDetailView(GroupMemberRequiredMixin, DetailView):
    model = FriendGroup
    template_name = 'expenses/group_detail.html'
    context_object_name = 'group'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        group = self.object
        balances = group.get_balances()
        ctx['balances'] = sorted(balances.items(), key=lambda kv: kv[1], reverse=True)
        ctx['simplified_debts'] = group.get_simplified_debts()
        ctx['my_balance'] = balances.get(self.request.user, Decimal('0.00'))
        
        # CHANGED: Fetch exactly the first 3 elements for page 1 setup
        ctx['expenses'] = group.expenses.select_related('paid_by').prefetch_related('splits').order_by('-updated_at')[:50]
        
        ctx['settlements'] = group.settlements.select_related('paid_by', 'paid_to')
        ctx['memberships'] = group.memberships.select_related('user')
        ctx['is_group_admin'] = group.is_admin(self.request.user) or self.request.user.is_staff
        ctx['activity_logs'] = group.activity_logs.select_related('actor')
        return ctx


class GroupArchiveToggleView(GroupAdminRequiredMixin, View):
    def post(self, request, pk):
        group = self.get_group()
        group.is_archived = not group.is_archived
        group.save(update_fields=['is_archived'])
        state = 'archived' if group.is_archived else 'reactivated'
        messages.success(request, f'Group "{group.name}" {state}.')
        return redirect('group_detail', pk=group.pk)

@login_required
def load_user_expenses(request):
    user_id = request.GET.get('user_id')
    group_id = request.GET.get('group_id')
    
    # Fetch expenses in this group where the user has a split
    expenses = Expense.objects.filter(
        group_id=group_id,
        splits__user_id=user_id
    ).distinct().values('id', 'description', 'amount')
    
    # Format the data into a simple list of dictionaries
    expense_list = [
        {'id': exp['id'], 'text': f"{exp['description']} (${exp['amount']})"} 
        for exp in expenses
    ]
    
    return JsonResponse({'expenses': expense_list})

class AddMemberView(GroupAdminRequiredMixin, View):
    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['pk'])

    # Inside your View:
    def get(self, request, pk):
        group = get_object_or_404(FriendGroup, pk=pk)
        
        # Pass BOTH group and user context
        form = AddMultipleMembersForm(group=group, user=request.user) 
        return render(request, 'expenses/add_member.html', {'form': form, 'group': group})

    def post(self, request, pk):
        group = get_object_or_404(FriendGroup, pk=pk)

        form = AddMultipleMembersForm(request.POST, group=group, user=request.user)
        if form.is_valid():
            selected_users = form.cleaned_data['users']
            add_to_past = form.cleaned_data['add_to_past_equal_expenses']

            with transaction.atomic():
                for user in selected_users:
                    # 1. Add user to standard members
                    group.members.add(user)

                    # 2. Add as Group Admin
                    # OPTION A: If you use a custom through-model (like GroupMembership or Membership)
                    # This searches for an intermediate table linking Group and User.
                    membership_model = group.members.through
                    
                    # We check if your membership table has an 'is_admin' column
                    if hasattr(membership_model, 'is_admin'):
                        membership_model.objects.update_or_create(
                            group=group, 
                            user=user, 
                            defaults={'is_admin': True}
                        )
                    
                    # OPTION B: If you use a direct 'admins' ManyToMany field on FriendGroup
                    elif hasattr(FriendGroup, 'admins'):
                        group.admins.add(user)

                    # 3. Run past equal expenses logic if checked
                    if add_to_past:
                        self.add_user_to_past_equal_expenses(group, user)

            messages.success(request, f"Successfully added {selected_users.count()} member(s) as group admins.")
            return redirect('group_detail', pk=group.pk)

        return render(request, self.template_name, {'form': form, 'group': group})

    def add_user_to_past_equal_expenses(self, group, user):
        """Helper method to add a single user to past equal expenses and recalculate splits."""
        past_equal_expenses = Expense.objects.filter(
            group=group, 
            split_type=Expense.SplitType.EQUAL
        )
        
        for expense in past_equal_expenses:
            if not expense.splits.filter(user=user).exists():
                expense.splits.model.objects.create(
                    expense=expense,
                    user=user,
                    share_amount=Decimal('0.00')
                )
                
                total_participants = expense.splits.count()
                if total_participants > 0:
                    new_share_amount = (expense.amount / total_participants).quantize(Decimal('0.01'))
                    expense.splits.update(share_amount=new_share_amount)
    
    
class RemoveMemberView(GroupAdminRequiredMixin, View):
    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['pk'])

    def post(self, request, pk, user_id):
        group = self.get_group()
        target = get_object_or_404(User, pk=user_id)
        balance = group.user_balance(target)
        if balance != Decimal('0.00'):
            messages.error(
                request,
                f'Cannot remove {target.get_username()}: they have an outstanding balance of {balance}. '
                'Settle up first.'
            )
            return redirect('group_detail', pk=group.pk)
        Membership.objects.filter(group=group, user=target).delete()
        ActivityLog.objects.create(
            group=group, actor=request.user,
            message=f'{request.user.get_username()} ({request.user.profile.display_name}) removed {target.get_username()} from the group.'
        )
        messages.success(request, f'{target.get_username()} removed from the group.')
        return redirect('group_detail', pk=group.pk)


class GroupDetailsExtendedView(GroupMemberRequiredMixin, View):
    template_name = 'expenses/group_other_details.html'

    def get(self, request, pk):
        group = get_object_or_404(FriendGroup, pk=pk)
        
        # Pull extended properties out of database context
        settlements = group.settlements.all().order_by('-date')
        activity_logs = group.activity_logs.all().order_by('-created_at')
        
        # Check administration privileges
        is_group_admin = group.memberships.filter(user=request.user, is_group_admin=True).exists()

        # Calculate Group & User Expense Breakdown
        total_group_expenses = group.total_expenses() or 0
        
        my_total_paid = Expense.objects.filter(
            group=group, 
            paid_by=request.user
        ).aggregate(total=Sum('amount'))['total'] or 0

        my_total_share = ExpenseSplit.objects.filter(
            expense__group=group, 
            user=request.user
        ).aggregate(total=Sum('share_amount'))['total'] or 0

        context = {
            'group': group,
            'settlements': settlements,
            'activity_logs': activity_logs,
            'is_group_admin': is_group_admin,
            'total_group_expenses': total_group_expenses,
            'my_total_paid': my_total_paid,
            'my_total_share': my_total_share,
        }
        return render(request, self.template_name, context)
    
    
# ---------------------------------------------------------------------------
# Split calculation helper
# ---------------------------------------------------------------------------
def build_expense_splits(expense, participants, split_type, post_data):
    """
    Deletes any existing splits on `expense` and rebuilds them according
    to `split_type`, reading extra per-user fields out of `post_data`
    (a QueryDict, typically request.POST).

    Returns a list of human-readable error strings; empty list means success.
    Raises nothing - caller decides whether to save inside a transaction.
    """
    errors = []
    participants = list(participants)
    if not participants:
        return ['You must select at least one participant.'], None

    total = money(expense.amount)
    splits_data = []  # list of (user, share_amount, percentage, shares)

    if split_type == Expense.SplitType.EQUAL:
        n = len(participants)
        base_share = money(total / n)
        shares = [base_share] * n
        # fix rounding remainder on the last participant
        remainder = money(total - base_share * n)
        if remainder != 0:
            shares[-1] = money(shares[-1] + remainder)
        for user, share in zip(participants, shares):
            splits_data.append((user, share, None, None))

    elif split_type == Expense.SplitType.EXACT:
        running_total = Decimal('0.00')
        for user in participants:
            raw = post_data.get(f'exact_amount_{user.id}', '0').strip() or '0'
            try:
                amt = money(Decimal(raw))
            except InvalidOperation:
                errors.append(f'Invalid exact amount for {user.get_username()}.')
                continue
            if amt < 0:
                errors.append(f'Exact amount for {user.get_username()} cannot be negative.')
                continue
            running_total += amt
            splits_data.append((user, amt, None, None))
        if not errors and money(running_total) != total:
            errors.append(
                f'Exact amounts add up to {running_total}, but the expense total is {total}. '
                'They must match exactly.'
            )

    elif split_type == Expense.SplitType.PERCENTAGE:
        running_pct = Decimal('0.00')
        for user in participants:
            raw = post_data.get(f'percentage_{user.id}', '0').strip() or '0'
            try:
                pct = Decimal(raw)
            except InvalidOperation:
                errors.append(f'Invalid percentage for {user.get_username()}.')
                continue
            if pct < 0:
                errors.append(f'Percentage for {user.get_username()} cannot be negative.')
                continue
            running_pct += pct
            share = money(total * pct / Decimal('100'))
            splits_data.append((user, share, pct, None))
        if not errors and money(running_pct) != Decimal('100.00'):
            errors.append(f'Percentages add up to {running_pct}%, but must add up to exactly 100%.')
        elif not errors:
            # fix any rounding remainder on the last participant
            assigned = sum(s[1] for s in splits_data)
            remainder = money(total - assigned)
            if remainder != 0 and splits_data:
                user, share, pct, shares = splits_data[-1]
                splits_data[-1] = (user, money(share + remainder), pct, shares)

    elif split_type == Expense.SplitType.SHARES:
        shares_list = []
        total_shares = 0
        for user in participants:
            raw = post_data.get(f'shares_{user.id}', '1').strip() or '1'
            try:
                sh = int(raw)
            except ValueError:
                errors.append(f'Invalid number of shares for {user.get_username()}.')
                continue
            if sh < 0:
                errors.append(f'Shares for {user.get_username()} cannot be negative.')
                continue
            shares_list.append((user, sh))
            total_shares += sh
        if not errors and total_shares == 0:
            errors.append('Total shares must be greater than zero.')
        elif not errors:
            assigned = Decimal('0.00')
            for idx, (user, sh) in enumerate(shares_list):
                if idx == len(shares_list) - 1:
                    share = money(total - assigned)  # last one absorbs rounding remainder
                else:
                    share = money(total * Decimal(sh) / Decimal(total_shares))
                    assigned += share
                splits_data.append((user, share, None, sh))
    else:
        errors.append('Unknown split type.')

    # PERSONAL: paid entirely by the creator; create a single split for the payer
    if split_type == Expense.SplitType.PERSONAL:
        splits_data = [(expense.paid_by, total, None, None)]

    if errors:
        return errors, None

    return [], splits_data


# ---------------------------------------------------------------------------
# Expenses
# ---------------------------------------------------------------------------
class ExpenseCreateView(GroupMemberRequiredMixin, View):
    template_name = 'expenses/expense_form.html'

    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def get(self, request, group_pk):
        group = self.get_group()
        form = ExpenseForm(group=group, initial={'paid_by': request.user})
        return render(request, self.template_name, {'group': group, 'form': form, 'is_new': True})

    def post(self, request, group_pk):
        group = self.get_group()
        form = ExpenseForm(request.POST, group=group)
        
        if form.is_valid():
            with transaction.atomic():
                expense = form.save(commit=False)
                expense.group = group
                expense.created_by = request.user
                
                # BACKGROUND CALCULATION: Sum exact amounts if split type is EXACT
                if expense.split_type == 'EXACT':
                    total_amount = Decimal('0.00')
                    participants = form.cleaned_data['participants']
                    
                    for participant in participants:
                        post_key = f'exact_amount_{participant.id}'
                        val = request.POST.get(post_key, '0.00')
                        try:
                            total_amount += Decimal(val)
                        except (ValueError, TypeError, InvalidOperation):
                            pass
                        
                    
                    expense.amount = total_amount

                # Perform validations now that the calculated amount is present
                if expense.amount <= 0:
                    messages.error(request, "The total calculated split amount must be greater than zero.")
                    return render(request, self.template_name, {'group': group, 'form': form, 'is_new': True})

                # Validate expense fields first (no DB write yet)
                expense.full_clean(exclude=['id'])

                # Build splits structure (validation-only) BEFORE saving expense
                participants_arg = form.cleaned_data['participants']
                if expense.split_type == Expense.SplitType.PERSONAL:
                    participants_arg = [request.user]

                errors, splits_data = build_expense_splits(
                    expense, participants_arg, expense.split_type, request.POST
                )

                if errors:
                    for e in errors:
                        messages.error(request, e)
                    # Preserve per-participant submitted values so the form re-renders with the user's inputs
                    for choice in form.fields['participants'].queryset:
                        cid = choice.id
                        choice.saved_exact_amount = request.POST.get(f'exact_amount_{cid}', '')
                        choice.saved_percentage = request.POST.get(f'percentage_{cid}', '')
                        choice.saved_shares = request.POST.get(f'shares_{cid}', '')
                    return render(request, self.template_name, {'group': group, 'form': form, 'is_new': True})

                # Persist expense and splits now validation passed
                expense.save()

                # Write splits
                expense.splits.all().delete()
                ExpenseSplit.objects.bulk_create([
                    ExpenseSplit(expense=expense, user=user, share_amount=share, percentage=pct, shares=sh)
                    for user, share, pct, sh in splits_data
                ])

                ActivityLog.objects.create(
                    group=group, actor=request.user,
                    message=f'{request.user.get_username()} ({request.user.profile.display_name}) added expense "{expense.description}" ({expense.amount}).'
                )
                
            try:
                participants_users = [u for u, _, _, _ in splits_data]
                broadcast_expense_notification(
                    expense=expense,
                    participants=participants_users,
                    actor=request.user,
                    change_type="created"
                )
            except Exception as e:
                pass # S
            
            messages.success(request, 'Expense added!')
            return redirect('group_detail', pk=group.pk)
            
        return render(request, self.template_name, {'group': group, 'form': form, 'is_new': True})
    
    
class ExpenseDetailView(GroupMemberRequiredMixin, DetailView):
    model = Expense
    template_name = 'expenses/expense_detail.html'
    context_object_name = 'expense'
    pk_url_kwarg = 'pk'

    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def get_queryset(self):
        return Expense.objects.filter(group_id=self.kwargs['group_pk'])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['group'] = self.group
        ctx['splits'] = self.object.splits.select_related('user')
        can_edit = self.group.is_admin(self.request.user) or self.object.created_by == self.request.user or self.request.user.is_staff
        ctx['can_edit'] = can_edit
        return ctx


class ExpenseUpdateView(GroupMemberRequiredMixin, View):
    template_name = 'expenses/expense_form.html'

    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def get_expense(self):
        return get_object_or_404(Expense, pk=self.kwargs['pk'], group_id=self.kwargs['group_pk'])

    def check_edit_permission(self, request, group, expense):
        if not (group.is_admin(request.user) or expense.created_by == request.user or request.user.is_staff):
            raise PermissionDenied('Only the group admin or the person who added this expense can edit it.')

    def get(self, request, group_pk, pk):
        group = self.get_group()
        expense = self.get_expense()
        self.check_edit_permission(request, group, expense)
        
        form = ExpenseForm(instance=expense, group=group, initial={
            'participants': expense.splits.values_list('user_id', flat=True)
        })

        # Create a quick mapping lookup from the database splits
        splits_map = {split.user_id: split for split in expense.splits.all()}

        # Inject the values directly into the form's queryset items
        for choice in form.fields['participants'].queryset:
            split = splits_map.get(choice.id)
            if split:
                # Adjust these attributes to match your actual Split model field names
                choice.saved_exact_amount = getattr(split, 'amount', None) or getattr(split, 'share_amount', '')
                choice.saved_percentage = getattr(split, 'percentage', '')
                choice.saved_shares = getattr(split, 'shares', '1') or getattr(split, 'share_units', '1')
            else:
                choice.saved_exact_amount = ''
                choice.saved_percentage = ''
                choice.saved_shares = '1'

        return render(request, self.template_name, {
            'group': group, 
            'form': form, 
            'is_new': False, 
            'expense': expense,
        })
        
        
    def post(self, request, group_pk, pk):
        group = self.get_group()
        expense = self.get_expense()
        self.check_edit_permission(request, group, expense)
        form = ExpenseForm(request.POST, instance=expense, group=group)
        
        if form.is_valid():
            with transaction.atomic():
                expense = form.save(commit=False)
                expense.group = group
                
                # FIX: Add background total amount calculation for EXACT split edits
                if expense.split_type == 'EXACT':
                    total_amount = Decimal('0.00')
                    participants = form.cleaned_data['participants']
                    for participant in participants:
                        post_key = f'exact_amount_{participant.id}'
                        val = request.POST.get(post_key, '0.00')
                        try:
                            total_amount += Decimal(val)
                        except (ValueError, TypeError, InvalidOperation):
                            pass
                    expense.amount = total_amount

                if expense.amount <= 0:
                    messages.error(request, "The total calculated split amount must be greater than zero.")
                    return render(request, self.template_name, {'group': group, 'form': form, 'is_new': False, 'expense': expense})

                # Validate expense first
                expense.full_clean(exclude=['id'])

                # Build splits (validation-only)
                participants_arg = form.cleaned_data['participants'] if expense.split_type != Expense.SplitType.PERSONAL else [expense.paid_by]
                errors, splits_data = build_expense_splits(
                    expense, participants_arg, expense.split_type, request.POST
                )
                if errors:
                    for e in errors:
                        messages.error(request, e)
                    # Preserve per-participant submitted values so the form re-renders with the user's inputs
                    for choice in form.fields['participants'].queryset:
                        cid = choice.id
                        choice.saved_exact_amount = request.POST.get(f'exact_amount_{cid}', '')
                        choice.saved_percentage = request.POST.get(f'percentage_{cid}', '')
                        choice.saved_shares = request.POST.get(f'shares_{cid}', '')
                    return render(request, self.template_name, {
                        'group': group, 'form': form, 'is_new': False, 'expense': expense,
                    })

                # Persist expense and splits now validation passed
                expense.save()
                expense.splits.all().delete()
                ExpenseSplit.objects.bulk_create([
                    ExpenseSplit(expense=expense, user=user, share_amount=share, percentage=pct, shares=sh)
                    for user, share, pct, sh in splits_data
                ])

                ActivityLog.objects.create(
                    group=group, actor=request.user,
                    message=f'{request.user.get_username()} ({request.user.profile.display_name}) edited expense "{expense.description}".'
                )
                
            try:
                participants_users = [u for u, _, _, _ in splits_data]
                broadcast_expense_notification(
                    expense=expense,
                    participants=participants_users,
                    actor=request.user,
                    change_type="modified"
                )
            except Exception as e:
                pass
            
            messages.success(request, 'Expense updated!')
            return redirect('group_detail', pk=group.pk)
            
        return render(request, self.template_name, {
            'group': group, 'form': form, 'is_new': False, 'expense': expense,
        })
        

class ExpenseDeleteView(GroupMemberRequiredMixin, DeleteView):
    model = Expense
    template_name = 'expenses/expense_confirm_delete.html'
    pk_url_kwarg = 'pk'

    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def get_queryset(self):
        return Expense.objects.filter(group_id=self.kwargs['group_pk'])

    def test_func(self):
        ok = super().test_func()
        if not ok:
            return False
        expense = self.get_object()
        return self.group.is_admin(self.request.user) or expense.created_by == self.request.user or self.request.user.is_staff

    def form_valid(self, form):
        # 1. Grab the expense object before deletion
        expense = self.get_object()
        
        # 2. Extract a list of user objects attached to its dynamic split rules
        # (Using a list comprehension to pull users out of the related splits manager)
        participants = [split.user for split in expense.splits.all() if split.user]

        # 3. Fire notification routine safely
        try:
            broadcast_expense_notification(
                expense=expense,
                participants=participants,
                actor=self.request.user,
                change_type="deleted"
            )
        except Exception:
            pass

        return super().form_valid(form)

    def get_success_url(self):
        messages.success(self.request, 'Expense deleted.')
        ActivityLog.objects.create(
            group=self.group, actor=self.request.user,
            message=f'{self.request.user.get_username()} deleted an expense.'
        )
        return reverse('group_detail', kwargs={'pk': self.group.pk})

# ---------------------------------------------------------------------------
# Settlements ("settle up")
# ---------------------------------------------------------------------------
class SettlementCreateView(GroupMemberRequiredMixin, View):
    template_name = 'expenses/settlement_form.html'

    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def get(self, request, group_pk):
        group = self.get_group()
        
        # Check if this request came from the Quick Record Payment confirmation
        if request.GET.get('quick_settle') == 'true':
            from_user_id = request.GET.get('from')
            to_user_id = request.GET.get('to')
            amount = request.GET.get('amount')
            
            if from_user_id and to_user_id and amount:
                paid_by = get_object_or_404(User, pk=from_user_id)
                paid_to = get_object_or_404(User, pk=to_user_id)
                
                # Double check that both users belong to this group before saving
                if (group.members.filter(id=paid_by.id).exists() and 
                    group.members.filter(id=paid_to.id).exists()):
                    
                    with transaction.atomic():
                        # Create and save the settlement model instantly
                        settlement = Settlement.objects.create(
                            group=group,
                            paid_by=paid_by,
                            paid_to=paid_to,
                            amount=amount,
                            date=datetime.date.today(),
                            created_by=request.user,
                            note="Quick settlement from dashboard"
                        )
                        
                        ActivityLog.objects.create(
                            group=group, 
                            actor=request.user,
                            message=f'{settlement.paid_by.get_username()} paid {settlement.paid_to.get_username()} {settlement.amount}.'
                        )
                        
                    messages.success(request, f'Settlement of {amount} recorded successfully!')
                    return redirect('group_detail', pk=group.pk)
        
        # Default behavior: render the full standalone entry form page
        initial = {'paid_by': request.user}
        suggested_to = request.GET.get('to')
        if suggested_to:
            initial['paid_to'] = suggested_to
        suggested_amount = request.GET.get('amount')
        if suggested_amount:
            initial['amount'] = suggested_amount
            
        form = SettlementForm(group=group, initial=initial)
        return render(request, self.template_name, {'group': group, 'form': form})

    def post(self, request, group_pk):
        # Keep your existing POST processing code completely intact for manual form submittals
        group = self.get_group()
        form = SettlementForm(request.POST, group=group)
        if form.is_valid():
            settlement = form.save(commit=False)
            settlement.group = group
            settlement.created_by = request.user
            settlement.full_clean(exclude=['id'])
            settlement.save()
            
            ActivityLog.objects.create(
                group=group, actor=request.user,
                message=f'{settlement.paid_by.get_username()} paid {settlement.paid_to.get_username()} {settlement.amount}.'
            )
            messages.success(request, 'Settlement recorded!')
            return redirect('group_detail', pk=group.pk)
        return render(request, self.template_name, {'group': group, 'form': form})
    
    
    

class SettlementDeleteView(GroupAdminRequiredMixin, View):
    def get_group(self):
        return get_object_or_404(FriendGroup, pk=self.kwargs['group_pk'])

    def post(self, request, group_pk, pk):
        group = self.get_group()
        settlement = get_object_or_404(Settlement, pk=pk, group=group)
        settlement.delete()
        messages.success(request, 'Settlement removed.')
        return redirect('group_detail', pk=group.pk)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------
class ProfileView(LoginRequiredMixin, View):
    template_name = 'expenses/profile.html'

    def get(self, request):
        profile, _ = Profile.objects.get_or_create(user=request.user)
        form = ProfileForm(instance=profile)
        return render(request, self.template_name, {'form': form})

    def post(self, request):
        profile, _ = Profile.objects.get_or_create(user=request.user)
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated!')
            return redirect('profile')
        return render(request, self.template_name, {'form': form})



class FriendProfileView(LoginRequiredMixin, View):
    template_name = 'expenses/friend_profile.html'

    def get(self, request, pk):
        # 1. Fetch the target user whose profile we want to explore
        target_user = get_object_or_404(User, pk=pk)
        
        # Security: Don't allow users to browse non-friends' networks
        if target_user != request.user and not Friendship.are_friends(request.user, target_user):
            messages.error(request, "You can only view profiles of mutual platform connections.")
            return redirect('manage_friends')

        # 2. Extract their friends list using your existing staticmethod helper
        their_friends = Friendship.get_friends(target_user)
        
        # 3. Extract your current friends to build an "already connected" lookup set
        your_friends_ids = set(Friendship.get_friends(request.user).values_list('id', flat=True))

        # 4. Attach status flags inline to avoid N+1 template queries
        friend_items = []
        for friend in their_friends:
            if friend == request.user:
                continue  # Skip yourself in their list
                
            friend_items.append({
                'user': friend,
                'is_already_friend': friend.id in your_friends_ids
            })

        context = {
            'target_user': target_user,
            'friend_items': friend_items,
        }
        return render(request, self.template_name, context)

    def post(self, request, pk):
        # This handles clicking "Add Friend" from inside the list
        user_to_add = get_object_or_404(User, pk=pk)
        
        try:
            Friendship.add_friend(request.user, user_to_add)
            messages.success(request, f"Connected! You are now friends with {user_to_add.username}.")
        except Exception as e:
            messages.error(request, "Could not add friend.")
            
        # Redirect back to the profile you were just browsing
        return redirect(request.META.get('HTTP_REFERER', 'manage_friends'))
# ---------------------------------------------------------------------------
# Admin-only: create a new friend account (no public signup exists)
# ---------------------------------------------------------------------------
@user_passes_test(staff_required, login_url='login')
def admin_create_friend(request):
    if request.method == 'POST':
        form = AdminCreateFriendForm(request.POST)
        if form.is_valid():
            user = form.save()
            Profile.objects.get_or_create(user=user)
            Friendship.add_friend(request.user, user)
            messages.success(request, f'Fake friend account "{user.username}" created successfully!')
            return redirect('admin_create_friend')
    else:
        form = AdminCreateFriendForm()
    return render(request, 'expenses/admin_create_friend.html', {'form': form})



# ---------------------------------------------------------------------------
# Inivitations & Friends
# ---------------------------------------------------------------------------
class ManageFriendsView(LoginRequiredMixin, View):
    template_name = 'expenses/manage_friends.html'

    def get(self, request):
        # Pass the current user context to build the dropdown options properly
        form = AddFriendForm(current_user=request.user)
        friends = Friendship.get_friends(request.user)
        return render(request, self.template_name, {'form': form, 'friends': friends})

    def post(self, request):
        form = AddFriendForm(request.POST, current_user=request.user)
        if form.is_valid():
            # ModelChoiceField returns the clean User model instance directly
            target_user = form.cleaned_data['friend_user']
            
            Friendship.add_friend(request.user, target_user)
            messages.success(request, f"Successfully added {target_user.username} as a friend!")
            return redirect('manage_friends')
                
        friends = Friendship.get_friends(request.user)
        return render(request, self.template_name, {'form': form, 'friends': friends})
    
    
    
    
class RemoveFriendView(LoginRequiredMixin, View):
    def post(self, request, friend_pk):
        friend = get_object_or_404(User, pk=friend_pk)
        
        # Delete both sides of the friendship link to sever the connection entirely
        deleted_count, _ = Friendship.objects.filter(
            (Q(user1=request.user, user2=friend) | Q(user1=friend, user2=request.user))
        ).delete()
        
        if deleted_count > 0:
            messages.success(request, f"Removed {friend.username} from your friends list.")
        else:
            messages.error(request, "Friendship link not found.")
            
        return redirect('manage_friends')



class InviteFriendView(LoginRequiredMixin, View):
    template_name = 'expenses/invite_friend.html'

    def get(self, request):
        return render(request, self.template_name, {'form': SendInvitationForm()})

    def post(self, request):
        form = SendInvitationForm(request.POST)
        action = request.POST.get('action')  # Matches 'name="action"' from HTML
        generated_link = None

        # CRITICAL FIX: Strip whitespace directly from post parameters 
        # to ensure empty spaces don't bypass checks.
        email_input = request.POST.get('email', '').strip()

        # Enforce email requirement if clicking "Send Email Invite"
        if action == 'email' and not email_input:
            form.add_error('email', 'Email field is required to send an email invitation.')

        if form.is_valid():
            # Only pull email from cleaned data if the user explicitly requested an email blast
            email = form.cleaned_data.get('email') if action == 'email' else None
            
            if email:
                # Remove stale invitations for this specific email
                Invitation.objects.filter(email=email, is_used=False).delete()

            # Create standard 7-day token
            code = secrets.token_urlsafe(32)
            expires_at = timezone.now() + datetime.timedelta(days=7)
            
            Invitation.objects.create(
                email=email,
                code=code,
                created_by=request.user,
                expires_at=expires_at
            )
            
            # Resolve system domains based on step 1 configurations
            if hasattr(settings, 'SITE_DOMAIN'):
                generated_link = f"https://{settings.SITE_DOMAIN}/join/{code}/"
            else:
                generated_link = request.build_absolute_uri(f"/join/{code}/")

            # Route 1: Direct Email Dispatching
            if action == 'email':
                subject = f"{request.user.first_name or request.user.username} invited you to SplitEase!"
                email_body = f"Hi!\n\nJoin SplitEase to settle split expenses with your friends. Click here to register:\n\n{generated_link}\n\nThis link expires in 7 days."
                
                try:
                    # CRITICAL FIX: Explicitly enforce fail_silently=False to see bugs in terminal console
                    send_mail(
                        subject,
                        email_body,
                        settings.DEFAULT_FROM_EMAIL,
                        [email],
                        fail_silently=False, 
                    )
                    messages.success(request, f"Invitation successfully sent to {email}!")
                    generated_link = None  # Clear out link component since it went via email
                    
                except Exception as e:
                    form.add_error(None, f"The email server failed to send the message: {str(e)}")
                    messages.error(request, "Failed to send invitation email. Check your SMTP configurations.")
            
            # Route 2: Simple Link Generation for Clipboard Copying
            else:
                messages.success(request, "Shareable invite link generated!")

        return render(request, self.template_name, {
            'form': form, 
            'generated_link': generated_link
        })
        
        


class AcceptInvitationSignUpView(View):
    template_name = 'registration/invite_signup.html'

    def get(self, request, code):
        invitation = get_object_or_404(Invitation, code=code)
        
        if not invitation.is_valid():
            messages.error(request, "This invitation link has expired or has already been used.")
            return redirect('login') # Replace with your landing path
            
        form = InvitationSignUpForm()
        return render(request, self.template_name, {'form': form, 'invitation': invitation})

    def post(self, request, code):
        invitation = get_object_or_404(Invitation, code=code)
        
        if not invitation.is_valid():
            messages.error(request, "Invalid or expired invitation token.")
            return redirect('login')

        form = InvitationSignUpForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                # 1. Create User
                new_user = form.save(commit=False)
                
                # FIX: Fallback to the POST request data if invitation.email is empty
                submitted_email = request.POST.get('email')
                new_user.email = invitation.email if invitation.email else submitted_email
                
                new_user.set_password(form.cleaned_data['password'])
                new_user.save()
                
                # 2. Complete/Settle Invitation model properties
                invitation.is_used = True
                invitation.used_at = timezone.now()
                invitation.user = new_user
                
                # FIX: If it was an open social link, update the invitation email reference now
                if not invitation.email:
                    invitation.email = submitted_email
                    
                invitation.save()
                
                # 3. Create Bidirectional Friendships implicitly
                Friendship.add_friend(invitation.created_by, new_user)
                
            # 4. Programmatically log user in directly upon registration completion
            login(request, new_user)
            messages.success(request, f"Welcome to SplitEase, {new_user.username}! You are now friends with {invitation.created_by.username}.")
            return redirect('group_list')
            
        return render(request, self.template_name, {'form': form, 'invitation': invitation})
    

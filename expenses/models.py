"""
Models for the Split-Expenses app.

Core domain:
    FriendGroup   - a group of friends who share expenses (e.g. "Roommates",
                    "Greece Trip 2026").
    Membership    - through-model linking a User to a FriendGroup, with a
                    per-group admin flag.
    Expense       - a single expense paid by one member and split among
                    a chosen set of participants, using one of several
                    splitting strategies.
    ExpenseSplit  - how much of an Expense each participant owes.
    Settlement    - a record of one member paying another to settle debt.
    Invitation    - email-based invitations to join the platform.
    Friendship    - many-to-many relationship between users to track friends.

Balance / debt-simplification logic lives on FriendGroup as helper
methods so both views and the admin/management commands can reuse it.
"""
from decimal import Decimal, ROUND_HALF_UP
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model # <-- ADD THIS IMPORT AT THE TOP
from django.utils.html import format_html  # Secures the HTML string

TWOPLACES = Decimal('0.01')


def money(value) -> Decimal:
    """Round a numeric value to 2 decimal places using standard rounding."""
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


class Profile(models.Model):
    """Extra, app-specific info attached to every auth User."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    nickname = models.CharField(max_length=50, blank=True)
    avatar_color = models.CharField(
        max_length=7, default='#4f46e5',
        help_text='Hex color used as this user\'s avatar background, e.g. #4f46e5'
    )
    
    # NEW: Payment Parameters for peer-to-peer transfers
    iris = models.CharField(
        max_length=100, 
        blank=True, 
        help_text="Mobile number or VAT/Tax ID registered with IRIS"
    )
    revolut = models.CharField(
        max_length=100, 
        blank=True, 
        help_text="Revolut username (RevTag) or payment link"
    )
    payzy = models.CharField(
        max_length=100, 
        blank=True, 
        help_text="Payzy username or phone number"
    )
    
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nickname or self.user.get_username()

    @property
    def display_name(self):
        return self.nickname or self.user.username
    

    @property
    def name_with_dot(self):
        """returns a clickable anchor tag enclosing a dot with the user's avatar color and the user's name next to it"""
        name = self.nickname or self.user.username
        profile_url = reverse('friend_profile', kwargs={'pk': self.user.pk})
    
        return format_html(
            '<a href="{}" style="text-decoration: none; color: inherit; display: inline-flex; align-items: center; gap: 6px;">'
            '<span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background-color: {}; flex-shrink: 0;"></span>'
            '<span>{}</span>'
            '</a>',
            profile_url,
            self.avatar_color,
            name
        )

    @property
    def name_with_dot_static(self):
        """returns a static span enclosing a dot with the user's avatar color and the user's name next to it (no anchor/href tag)"""
        name = self.nickname or self.user.username

        return format_html(
            '<span style="display: inline-flex; align-items: center; gap: 6px;">'
            '<span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background-color: {}; flex-shrink: 0;"></span>'
            '<span>{}</span>'
            '</span>',
            self.avatar_color,
            name
        )



class Invitation(models.Model):
    """General or Email-based invitation token valid for 7 days."""
    # CHANGED: Allow blank/null for purely social links
    email = models.EmailField(null=True, blank=True)
    code = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='invitations_sent'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    used_at = models.DateTimeField(null=True, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='invitation_used'
    )

    class Meta:
        ordering = ['-created_at']

    def is_expired(self):
        return timezone.now() > self.expires_at

    def is_valid(self):
        return not self.is_used and not self.is_expired()


class Friendship(models.Model):
    """Many-to-many relationship tracking users who are friends."""
    user1 = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='friendships_initiated'
    )
    user2 = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='friendships_received'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('user1', 'user2')]
        indexes = [
            models.Index(fields=['user1', 'user2']),
            models.Index(fields=['user2', 'user1']),
        ]

    def __str__(self):
        return f'{self.user1.username} <-> {self.user2.username}'

    @staticmethod
    def add_friend(user1, user2):
        """Create a bidirectional friendship between two users."""
        if user1.id == user2.id:
            raise ValidationError('A user cannot be friends with themselves.')
        
        Friendship.objects.get_or_create(user1=user1, user2=user2)
        Friendship.objects.get_or_create(user1=user2, user2=user1)

    @staticmethod
    def are_friends(user1, user2):
        """Check if two users are friends."""
        return Friendship.objects.filter(user1=user1, user2=user2).exists()

    @staticmethod
    def get_friends(user):
        """Get all friends of a user."""
        User = get_user_model() # This fetches the actual Model class dynamically
        return User.objects.filter(
            Q(friendships_initiated__user2=user) |
            Q(friendships_received__user1=user)
        ).distinct()


class FriendGroup(models.Model):
    """A group of friends that shares expenses together."""
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through='Membership', related_name='friend_groups'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name='created_groups'
    )
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    currency = models.CharField(max_length=16, default='EUR')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('group_detail', kwargs={'pk': self.pk})

    # ------------------------------------------------------------------
    # Balance / debt-simplification logic
    # ------------------------------------------------------------------
    def get_balances(self, exclude_settlements=False):
        """
        Returns dict {user: Decimal net_balance} for every member of the
        group. Positive balance => the group owes this user money.
        Negative balance => this user owes the group money.
        """
        balances = {member: Decimal('0.00') for member in self.members.all()}

        # Every expense: the payer is credited the full amount, every
        # participant (including possibly the payer) is debited their share.
        expenses = Expense.objects.filter(group=self).prefetch_related('splits__user').select_related('paid_by')
        for expense in expenses:
            if expense.paid_by in balances:
                balances[expense.paid_by] += expense.amount
            for split in expense.splits.all():
                if split.user in balances:
                    balances[split.user] -= split.share_amount

        # Only process settlements if not explicitly excluded
        if not exclude_settlements:
            settlements = Settlement.objects.filter(group=self).select_related('paid_by', 'paid_to')
            for s in settlements:
                if s.paid_by in balances:
                    balances[s.paid_by] += s.amount
                if s.paid_to in balances:
                    balances[s.paid_to] -= s.amount

        return {user: money(val) for user, val in balances.items()}

    def get_simplified_debts(self):
        """
        Calculates optimal minimum debt settlements from raw expenses, 
        then subtracts any existing recorded settlements directly from those 
        suggested transactions instead of recalculating the entire debt graph.
        """
        # 1. Get raw balances ignoring recorded settlements
        raw_balances = self.get_balances(exclude_settlements=True)

        creditors = []
        debtors = []
        for user, balance in raw_balances.items():
            if balance > Decimal('0.005'):
                creditors.append([user, balance])
            elif balance < Decimal('-0.005'):
                debtors.append([user, -balance])

        creditors.sort(key=lambda x: x[1], reverse=True)
        debtors.sort(key=lambda x: x[1], reverse=True)

        transactions = []
        i, j = 0, 0
        while i < len(debtors) and j < len(creditors):
            debtor, debt_amount = debtors[i]
            creditor, credit_amount = creditors[j]
            settled_amount = money(min(debt_amount, credit_amount))

            if settled_amount > 0:
                transactions.append({
                    'from_user': debtor,
                    'to_user': creditor,
                    'amount': settled_amount,
                })

            debtors[i][1] -= settled_amount
            creditors[j][1] -= settled_amount

            if debtors[i][1] <= Decimal('0.005'):
                i += 1
            if creditors[j][1] <= Decimal('0.005'):
                j += 1

        # 2. Subtract already recorded settlements directly using Settlement model
        settlements = Settlement.objects.filter(group=self)
        
        active_transactions = []
        for tx in transactions:
            # Sum up settlements paid between these exact two users
            paid_amount = sum(
                s.amount for s in settlements 
                if s.paid_by == tx['from_user'] and s.paid_to == tx['to_user']
            )
            
            remaining_debt = tx['amount'] - paid_amount
            if remaining_debt > Decimal('0.005'):
                tx['amount'] = money(remaining_debt)
                active_transactions.append(tx)

        return active_transactions

    def user_balance(self, user):
        return self.get_balances().get(user, Decimal('0.00'))

    def total_expenses(self):
        return Expense.objects.filter(group=self).aggregate(
            total=models.Sum('amount')
        )['total'] or Decimal('0.00')

    def is_member(self, user):
        return self.memberships.filter(user=user).exists()

    def is_admin(self, user):
        return self.memberships.filter(user=user, is_group_admin=True).exists()


class Membership(models.Model):
    """Through-model: which users belong to which groups, and who is a
    per-group admin (can add/remove members, edit/delete any expense)."""
    group = models.ForeignKey(FriendGroup, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='memberships')
    is_group_admin = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('group', 'user')
        ordering = ['-is_group_admin', 'user__username']

    def __str__(self):
        return f'{self.user} in {self.group}'


class Expense(models.Model):
    """A single expense, paid by one member, split among participants."""

    class SplitType(models.TextChoices):
        EQUAL = 'EQUAL', 'Split equally'
        PERSONAL = 'PERSONAL', 'Personal (only paid by creator)'
        EXACT = 'EXACT', 'Exact amounts'
        PERCENTAGE = 'PERCENT', 'By percentage'
        SHARES = 'SHARES', 'By shares'

    group = models.ForeignKey(FriendGroup, on_delete=models.CASCADE, related_name='expenses')
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='expenses_paid'
    )
    split_type = models.CharField(max_length=10, choices=SplitType.choices, default=SplitType.EQUAL)
    date = models.DateField(auto_now_add=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='expenses_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f'{self.description} ({self.amount})'

    def get_absolute_url(self):
        return reverse('expense_detail', kwargs={'group_pk': self.group_id, 'pk': self.pk})

    def clean(self):
        if self.paid_by_id and self.group_id and not self.group.is_member(self.paid_by):
            raise ValidationError('The payer must be a member of the group.')

    def total_split(self):
        return self.splits.aggregate(total=models.Sum('share_amount'))['total'] or Decimal('0.00')

    def is_balanced(self):
        return money(self.total_split()) == money(self.amount)


class ExpenseSplit(models.Model):
    """How much of a given Expense one participant owes."""
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name='splits')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='expense_splits')
    share_amount = models.DecimalField(max_digits=10, decimal_places=2)
    percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    shares = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ('expense', 'user')
        ordering = ['user__username']

    def __str__(self):
        return f'{self.user} owes {self.share_amount} for {self.expense}'


class Settlement(models.Model):
    """Record of one member paying another to settle up a debt."""
    group = models.ForeignKey(FriendGroup, on_delete=models.CASCADE, related_name='settlements')
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='settlements_paid'
    )
    paid_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='settlements_received'
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    date = models.DateField(default=timezone.now)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='settlements_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f'{self.paid_by} paid {self.paid_to}: {self.amount}'

    def clean(self):
        if self.paid_by_id == self.paid_to_id:
            raise ValidationError('A user cannot settle up with themselves.')


class ActivityLog(models.Model):
    """Lightweight audit trail of who did what, shown on the group page."""
    group = models.ForeignKey(FriendGroup, on_delete=models.CASCADE, related_name='activity_logs')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    message = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.message

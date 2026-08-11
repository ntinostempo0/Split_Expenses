from decimal import Decimal, InvalidOperation
import uuid
import secrets
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from .models import Expense, ExpenseSplit, FriendGroup, Membership, Settlement, money, Friendship


User = get_user_model()

class FriendGroupForm(forms.ModelForm):
    class Meta:
        model = FriendGroup
        fields = ['name', 'description', 'currency']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'e.g. Athens Trip 2026'}),
            'description': forms.Textarea(attrs={'class': 'input', 'rows': 3, 'placeholder': 'Optional description'}),
            'currency': forms.TextInput(attrs={'class': 'input', 'maxlength': 3, 'placeholder': 'e.g. EUR, USD'}),
        }


class AddMultipleMembersForm(forms.Form):
    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=forms.SelectMultiple(attrs={'class': 'searchable-select', 'multiple': 'multiple'}),
        label='Select Friends to Add',
    )
    # REMOVED: make_admin checkbox field is no longer needed!
    
    add_to_past_equal_expenses = forms.BooleanField(
        required=False, 
        label='Add new members to all previous equally split expenses'
    )

    # Pass the 'user' parameter into the constructor
    def __init__(self, *args, group=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if group and user:
            # 1. Fetch only users who are friends with the current user
            friends_queryset = Friendship.get_friends(user)

            # 2. Collect IDs of people who are already members of this group
            existing_member_ids = group.members.values_list('id', flat=True)

            # 3. Filter your friends to exclude those already in the group
            self.fields['users'].queryset = (
                friends_queryset.filter(is_active=True)
                .exclude(id__in=existing_member_ids)
                .order_by('username')
            )

            # Custom display formatting for the selection options (using your profile display_name)
            self.fields['users'].label_from_instance = lambda obj: getattr(obj, 'profile', None) and obj.profile.display_name or obj.username

 

class ExpenseForm(forms.ModelForm):
    
    
    
    amount = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'input', 
            'placeholder': ' ',
            'inputmode': 'decimal',  # Forces mobile number pads
        }),
        label='Amount'
    )

    participants = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        label='Split between',
    )

    class Meta:
        model = Expense
        fields = ['description', 'amount', 'paid_by', 'split_type', 'notes']
        widgets = {
            'description': forms.TextInput(attrs={'class': 'input', 'placeholder': ' '}),
            # Added 'searchable-select' class to both targets below
            'paid_by': forms.Select(attrs={'class': 'input searchable-select'}),
            'split_type': forms.Select(attrs={'class': 'input searchable-select', 'id': 'id_split_type'}),
            'notes': forms.Textarea(attrs={'class': 'input', 'rows': 2, 'placeholder': ' '}),
        }

    def __init__(self, *args, group=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group
        if group:
            member_qs = User.objects.filter(memberships__group=group).order_by('username')
            self.fields['paid_by'].queryset = member_qs
            self.fields['participants'].queryset = member_qs
            if not self.instance.pk:
                self.fields['participants'].initial = member_qs

        self.fields['paid_by'].label_from_instance = lambda obj: f"{obj.profile.nickname or obj.username}"

    # FIX: Intercept the string value, swap ',' to '.', and transform it into a Decimal object
    def clean_amount(self):
        amount_val = self.cleaned_data.get('amount')
        if not amount_val:
            return None
            
        # Clean up any European style commas, spaces, or currency symbols if copy-pasted
        raw_string = str(amount_val).replace(',', '.').strip()
        
        try:
            cleaned_decimal = Decimal(raw_string)
            return cleaned_decimal
        except (InvalidOperation, ValueError):
            raise forms.ValidationError("Enter a valid number.")

    def clean(self):
        cleaned_data = super().clean()
        split_type = cleaned_data.get('split_type')
        amount = cleaned_data.get('amount')  # This is now a clean Decimal object or None thanks to clean_amount

        # If it's NOT exact split type, amount is strictly required
        if split_type != 'EXACT' and not amount:
            self.add_error('amount', 'Amount is required for this split type.')

        if amount and amount <= 0:
            self.add_error('amount', 'Amount must be greater than zero.')

        return cleaned_data
           
        


class SettlementForm(forms.ModelForm):
    class Meta:
        model = Settlement
        fields = ['paid_by', 'paid_to', 'amount', 'date', 'note']
        widgets = {
            'paid_by': forms.Select(attrs={'class': 'input'}),
            'paid_to': forms.Select(attrs={'class': 'input'}),
            'amount': forms.NumberInput(attrs={'class': 'input', 'step': '0.01', 'min': '0.01'}),
            'date': forms.DateInput(attrs={'class': 'input', 'type': 'date'}),
            'note': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Optional note'}),
        }

    def __init__(self, *args, group=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group
        if group:
            member_qs = User.objects.filter(memberships__group=group).order_by('username')
            self.fields['paid_by'].queryset = member_qs
            self.fields['paid_to'].queryset = member_qs
            
        self.fields['paid_by'].label_from_instance = lambda obj: f"{obj.profile.nickname or obj.username}"
        self.fields['paid_to'].label_from_instance = lambda obj: f"{obj.profile.nickname or obj.username}"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('paid_by') and cleaned.get('paid_to') and cleaned['paid_by'] == cleaned['paid_to']:
            raise ValidationError('A member cannot settle up with themselves.')
        return cleaned


class ProfileForm(forms.ModelForm):
    class Meta:
        from .models import Profile
        model = Profile
        fields = ['nickname', 'avatar_color', 'iris', 'revolut', 'payzy']
        widgets = {
            # FIXED: Added placeholder="" to all text components to satisfy the CSS engine
            'nickname': forms.TextInput(attrs={'class': 'input', 'placeholder': ''}),
            'avatar_color': forms.TextInput(attrs={'class': 'input', 'type': 'color'}),
            'iris': forms.TextInput(attrs={
                'class': 'input',
                'placeholder': '',
            }),
            'revolut': forms.TextInput(attrs={
                'class': 'input',
                'placeholder': '',
            }),
            'payzy': forms.TextInput(attrs={
                'class': 'input',
                'placeholder': '',
            }),
        }




class AdminCreateFriendForm(forms.ModelForm):
    """
    Used ONLY by staff/admin users to quickly create a friend account.
    Only requires a username — email and password are auto-generated.
    """
    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'input'
            field.required = False  # Make first_name / last_name optional
        self.fields['username'].required = True

    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Auto-generate email if missing
        if not user.email:
            user.email = f"{user.username.lower()}_{uuid.uuid4().hex[:6]}@placeholder.local"
        
        # Generate a secure random password
        random_password = secrets.token_urlsafe(16)
        user.set_password(random_password)
        
        if commit:
            user.save()
        return user



class AddFriendForm(forms.Form):
    friend_user = forms.ModelChoiceField(
        queryset=User.objects.none(),
        widget=forms.Select(attrs={'class': 'input searchable-select'}),
        label="Select a User",
        empty_label=""  # Keep this empty so the select2 custom placeholder text behaves correctly
    )

    def __init__(self, *args, **kwargs):
        current_user = kwargs.pop('current_user', None)
        super().__init__(*args, **kwargs)

        if current_user:
            existing_friend_ids = Friendship.get_friends(current_user).values_list('id', flat=True)
            
            self.fields['friend_user'].queryset = User.objects.exclude(
                id=current_user.id
            ).exclude(
                id__in=existing_friend_ids
            ).order_by('username')
            
            self.fields['friend_user'].label_from_instance = lambda obj: getattr(obj, 'profile', None) and obj.profile.display_name or obj.username      
   
   
            
class SendInvitationForm(forms.Form):
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={'class': 'input', 'placeholder': 'friend@example.com'}),
        label="Friend's Email Address"
    )

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email:
            email = email.lower()
            if User.objects.filter(email=email).exists():
                raise forms.ValidationError("A user with this email address is already registered.")
        return email
    

class InvitationSignUpForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'input', 'placeholder': 'Choose a strong password'}),
        label="Password"
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'input', 'placeholder': 'Repeat your password'}),
        label="Confirm Password"
    )

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'input', 'placeholder': 'johndoe'}),
            'first_name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'John'}),
            'last_name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Doe'}),
        }

    # FIX: Ensure a valid unique email addresses validation layer
    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")
        
        # Pull the manually injected field out of the request tracking
        email = self.data.get('email')
        
        if not email:
            self.add_error(None, ValidationError("An email address is required."))
        elif User.objects.filter(email__iexact=email).exists():
            self.add_error(None, ValidationError("This email address is already registered."))
        else:
            cleaned_data['email'] = email

        if password and confirm_password and password != confirm_password:
            raise ValidationError("Passwords do not match.")
            
        return cleaned_data

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is already taken.")
        return username

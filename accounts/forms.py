from django import forms
from django.contrib.auth.models import User

from .models import Profile, Trainer, TrainerAssignment, Customer, Resource
from .validators import (
    validate_first_name,
    validate_last_name,
    validate_signup_username,
    validate_signup_email,
    validate_password_strength,
    validate_password_confirmation,
    validate_phone_e164,
    validate_trainer_address,
)


class BaseSignupForm(forms.Form):
    """Shared signup validation aligned with admin panel standards."""

    first_name = forms.CharField(
        max_length=50,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. John',
            'autocomplete': 'given-name',
        }),
    )
    last_name = forms.CharField(
        max_length=50,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. Doe',
            'autocomplete': 'family-name',
        }),
    )
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. johndoe',
            'autocomplete': 'username',
        }),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. john@example.com',
            'autocomplete': 'email',
        }),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter password',
            'autocomplete': 'new-password',
        }),
    )
    password2 = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Re-enter password',
            'autocomplete': 'new-password',
        }),
    )
    phone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. +923001234567',
            'autocomplete': 'tel',
        }),
    )

    def clean_first_name(self):
        return validate_first_name(self.cleaned_data.get('first_name'))

    def clean_last_name(self):
        return validate_last_name(self.cleaned_data.get('last_name'))

    def clean_username(self):
        return validate_signup_username(self.cleaned_data.get('username'))

    def clean_email(self):
        return validate_signup_email(self.cleaned_data.get('email'))

    def clean_password(self):
        return validate_password_strength(self.cleaned_data.get('password'))

    def clean_password2(self):
        password = self.cleaned_data.get('password')
        password2 = self.cleaned_data.get('password2')
        return validate_password_confirmation(password, password2)

    def clean_phone(self):
        return validate_phone_e164(self.cleaned_data.get('phone'))

    def get_signup_session_data(self, role, extra=None):
        data = {
            'first_name': self.cleaned_data['first_name'],
            'last_name': self.cleaned_data['last_name'],
            'username': self.cleaned_data['username'],
            'email': self.cleaned_data['email'],
            'password': self.cleaned_data['password'],
            'phone': self.cleaned_data['phone'],
            'role': role,
        }
        if extra:
            data.update(extra)
        return data


class CustomerSignupForm(BaseSignupForm):
    """Customer signup with production-ready validation."""


class TrainerSignupForm(BaseSignupForm):
    """Trainer signup (OTP flow) with address validation."""

    address = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Enter your full address',
        }),
    )

    def clean_address(self):
        return validate_trainer_address(self.cleaned_data.get('address'))

    def get_signup_session_data(self, role='trainer', extra=None):
        extra = extra or {}
        extra['address'] = self.cleaned_data['address']
        return super().get_signup_session_data(role=role, extra=extra)


class TrainerAssignmentForm(forms.ModelForm):
    trainer = forms.ModelChoiceField(
        queryset=Trainer.objects.filter(is_verified=True),
        empty_label="Select a trainer...",
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Assignment notes, special instructions, etc.'
        })
    )

    class Meta:
        model = TrainerAssignment
        fields = ['trainer', 'notes']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['trainer'].label_from_instance = self.trainer_label_from_instance

    def trainer_label_from_instance(self, trainer):
        active_clients = trainer.assigned_customers.filter(is_active=True).count()
        rating = trainer.average_rating or 0
        return f"{trainer.profile.user.get_full_name()} - {active_clients} clients - {rating:.1f}★"


class AdminMessageForm(forms.Form):
    sender = forms.ChoiceField(
        choices=[
            ('trainer', 'From Trainer to Customer'),
            ('customer', 'From Customer to Trainer'),
        ],
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    subject = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Message subject'
        })
    )

    message = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 6,
            'placeholder': 'Type your message here...'
        })
    )


class ResourceSharingForm(forms.Form):
    customers = forms.ModelMultipleChoiceField(
        queryset=Customer.objects.filter(
            subscription__is_active=True,
            subscription__plan__trainer_support=True
        ),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        required=True
    )

    message = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Optional message to include with the resource...'
        }),
        label="Personal Message"
    )

    notify_email = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label="Send email notification"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['customers'].label_from_instance = self.customer_label_from_instance

    def customer_label_from_instance(self, customer):
        trainer_name = "No Trainer"
        try:
            if customer.trainer_assignment.is_active:
                trainer_name = customer.trainer_assignment.trainer.profile.user.get_full_name()
        except Exception:
            pass
        return f"{customer.profile.user.get_full_name()} - {trainer_name}"

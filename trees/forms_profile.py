from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models.functions import Lower
from django.utils import timezone
from datetime import timedelta

from .models import Profile
from .form_styling import StyledFormMixin
from .image_optimization import optimize_image_upload


class ProfileForm(StyledFormMixin, forms.ModelForm):
    def clean_profile_picture(self):
        return optimize_image_upload(
            self.cleaned_data.get("profile_picture"), max_edge=512
        )

    def clean_cover_image(self):
        return optimize_image_upload(self.cleaned_data.get("cover_image"), max_edge=1920)

    class Meta:
        model = Profile
        fields = [
            'profile_picture',
            'cover_image',
            'bio',
            'location',
            'website',
            'account_type',
            'language',
        ]
        widgets = {
            'profile_picture': forms.ClearableFileInput(attrs={'class': 'settings-file-input'}),
            'cover_image': forms.ClearableFileInput(attrs={'class': 'settings-file-input'}),
            'bio': forms.Textarea(attrs={'class': 'settings-field', 'rows': 4}),
            'location': forms.TextInput(attrs={'class': 'settings-field', 'autocomplete': 'address-level2'}),
            'website': forms.URLInput(attrs={'class': 'settings-field', 'autocomplete': 'url'}),
            'account_type': forms.Select(attrs={'class': 'settings-field'}),
            'language': forms.Select(attrs={'class': 'settings-field'}),
        }

class UserForm(StyledFormMixin, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        self.profile = kwargs.pop('profile', None)
        super().__init__(*args, **kwargs)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'username', 'email']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'settings-field', 'autocomplete': 'given-name'}),
            'last_name': forms.TextInput(attrs={'class': 'settings-field', 'autocomplete': 'family-name'}),
            'username': forms.TextInput(attrs={'class': 'settings-field', 'autocomplete': 'username'}),
            'email': forms.EmailInput(attrs={'class': 'settings-field', 'autocomplete': 'email'}),
        }

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if username == self.instance.username:
            return username
        if User.objects.annotate(lower_username=Lower('username')).filter(
            lower_username=username.lower()
        ).exclude(pk=self.instance.pk).exists():
            raise ValidationError('That username is already taken.')
        if self.profile and self.profile.username_changed_at:
            next_change = self.profile.username_changed_at + timedelta(days=30)
            if timezone.now() < next_change:
                raise ValidationError(
                    f'You can change your username again on {next_change:%B %d, %Y}.'
                )
        return username

class PasswordChangeForm(StyledFormMixin, forms.Form):
    old_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'settings-field', 'autocomplete': 'current-password'}),
        required=True,
        label='Old password',
    )
    new_password1 = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'settings-field', 'autocomplete': 'new-password'}),
        required=True,
        label='New password',
    )
    new_password2 = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'settings-field', 'autocomplete': 'new-password'}),
        required=True,
        label='Confirm password',
    )

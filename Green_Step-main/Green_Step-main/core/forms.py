import re
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from .models import Profile

class ExtendedRegisterForm(UserCreationForm):
    department = forms.ChoiceField(
        choices=Profile.DEPARTMENTS,
        widget=forms.Select(attrs={
            'class': 'w-full border-2 border-slate-200 p-4 rounded-xl font-bold focus:border-green-500 outline-none'
        })
    )

    class Meta(UserCreationForm.Meta):
        fields = UserCreationForm.Meta.fields + ('email',)

    def clean_username(self):
        # 1. Grab the username the user just typed into the form
        username = self.cleaned_data.get('username')

        if username:
            # 2. Length Check (Must be at least 3 characters)
            if len(username) < 3:
                raise ValidationError("Username must be at least 3 characters long.")

            # 3. Character Check (No spaces or special symbols like @, #, !)
            if not re.match(r'^[a-zA-Z0-9_]+$', username):
                raise ValidationError("Username can only contain letters, numbers, and underscores.")

            # 4. Reserved Words Check (Block users from pretending to be admins)
            reserved_names = ['admin', 'root', 'manager', 'support', 'system', 'superuser']
            if username.lower() in reserved_names:
                raise ValidationError("This username is reserved by the system.")

        # 5. If it passes all tests, return the clean username to be saved
        return username
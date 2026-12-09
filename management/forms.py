from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from accounts.models import User
from fleet.models import Matatu


class ConductorForm(forms.ModelForm):
    password1 = forms.CharField(
        label="Password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Required for a new conductor. Leave blank to keep the current password.",
    )
    password2 = forms.CharField(
        label="Confirm password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    matatu = forms.ModelChoiceField(
        queryset=Matatu.objects.all().order_by("registration_number"),
        required=False,
        label="Assigned matatu",
        help_text="Choose the vehicle this conductor will operate.",
    )
    is_active = forms.BooleanField(required=False, label="Active account")

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone_number",
        )
        widgets = {
            "username": forms.TextInput(attrs={"autocomplete": "username"}),
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "phone_number": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_new = self.instance.pk is None

        if self.is_new:
            self.fields["password1"].required = True
            self.fields["password2"].required = True
            self.initial["is_active"] = True
        else:
            direct_matatu = self.instance.matatu
            owner_matatu = Matatu.objects.filter(owner=self.instance).first()
            assigned_matatu = direct_matatu or owner_matatu
            self.initial["matatu"] = assigned_matatu.pk if assigned_matatu else None
            self.initial["is_active"] = self.instance.is_active

    def clean_phone_number(self):
        phone = (self.cleaned_data.get("phone_number") or "").strip()
        if phone:
            existing = User.objects.filter(phone_number=phone)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                raise ValidationError("Another account already uses this phone number.")
        return phone or None

    def clean_matatu(self):
        matatu = self.cleaned_data.get("matatu")
        if not matatu:
            return None

        direct_conflict = User.objects.filter(
            role=User.CONDUCTOR,
            matatu=matatu,
        )
        if self.instance.pk:
            direct_conflict = direct_conflict.exclude(pk=self.instance.pk)
        if direct_conflict.exists():
            conflict = direct_conflict.first()
            raise ValidationError(
                f"{matatu.registration_number} is already assigned to {conflict.username}."
            )

        owner = matatu.owner
        if (
            owner
            and owner.pk != getattr(self.instance, "pk", None)
            and owner.role == User.CONDUCTOR
        ):
            raise ValidationError(
                f"{matatu.registration_number} is already assigned to {owner.username}."
            )
        return matatu

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")

        if password1 or password2:
            if password1 != password2:
                self.add_error("password2", "The two passwords did not match.")
            elif password1:
                candidate = self.instance
                candidate.username = cleaned.get("username", candidate.username)
                candidate.email = cleaned.get("email", candidate.email)
                candidate.first_name = cleaned.get("first_name", candidate.first_name)
                candidate.last_name = cleaned.get("last_name", candidate.last_name)
                candidate.role = User.CONDUCTOR
                try:
                    validate_password(password1, candidate)
                except ValidationError as error:
                    self.add_error("password1", error)
        return cleaned

    def save(self, commit=True):
        conductor = super().save(commit=False)
        conductor.role = User.CONDUCTOR
        conductor.is_active = bool(self.cleaned_data.get("is_active", False))

        password = self.cleaned_data.get("password1")
        if password:
            conductor.set_password(password)

        if commit:
            conductor.save()
            self.save_m2m()
        return conductor

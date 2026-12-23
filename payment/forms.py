from django import forms

from payment.phone import normalize_kenyan_phone


class PhoneConfirmForm(forms.Form):
    phone_number = forms.CharField(
        label="M-Pesa phone number",
        max_length=32,
        help_text="Enter the Kenyan M-Pesa number you will pay from.",
    )
    confirm = forms.BooleanField(
        label="I confirm this is the M-Pesa number I will pay from",
        required=True,
    )

    def clean_phone_number(self):
        normalized = normalize_kenyan_phone(self.cleaned_data["phone_number"])
        if normalized is None:
            raise forms.ValidationError("Enter a valid Kenyan M-Pesa phone number.")
        return normalized

from django import forms
from django.utils.html import strip_tags


class OrderForm(forms.Form):
    first_name = forms.CharField(
        max_length=70,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Ім'я",
            }
        ),
    )
    last_name = forms.CharField(
        max_length=70,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Прізвище",
            }
        ),
    )
    email = forms.EmailField(
        disabled=True,
        widget=forms.EmailInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black bg-gray-50",
                "placeholder": "Email",
            }
        ),
    )
    company = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Компанія (необов'язково)",
            }
        ),
    )
    address1 = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black pr-10",
                "placeholder": "Адреса (рядок 1)",
            }
        ),
    )
    address2 = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Адреса (рядок 2, необов'язково)",
            }
        ),
    )
    city = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Місто",
            }
        ),
    )
    country = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Країна",
            }
        ),
    )
    province = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Область",
            }
        ),
    )
    postal_code = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black",
                "placeholder": "Поштовий індекс",
            }
        ),
    )
    phone = forms.CharField(
        max_length=15,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "w-full px-4 py-3 border border-black rounded-none text-black placeholder-gray-500 focus:outline-none focus:border-black pr-10",
                "placeholder": "Телефон (необов'язково)",
            }
        ),
    )

    # Ініціалізація замовлення, форма для замовлення0. Якщо користувач зареєстрвоаний, то в кожне поле будемо намагатися поставити дані які він записав при реєстрації
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user:
            self.fields["first_name"].initial = user.first_name
            self.fields["last_name"].initial = user.last_name
            self.fields["email"].initial = user.email
            self.fields["company"].initial = user.company
            self.fields["address1"].initial = user.address1
            self.fields["address2"].initial = user.address2
            self.fields["city"].initial = user.city
            self.fields["country"].initial = user.country
            self.fields["province"].initial = user.province
            self.fields["postal_code"].initial = user.postal_code
            self.fields["phone"].initial = user.phone

    def clean(self):
        cleaned_data = super().clean()
        for field in [
            "company",
            "address1",
            "address2",
            "city",
            "country",
            "province",
            "postal_code",
            "phone",
        ]:
            if cleaned_data.get(field):
                cleaned_data[field] = strip_tags(cleaned_data[field])
        return cleaned_data

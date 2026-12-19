from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth import get_user_model, authenticate
from django.utils.html import strip_tags
from django.core.validators import RegexValidator

# вбудована функція, отримує функцію що записана у сеттінг
User = get_user_model()


class CustomUserCreationForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "EMAIL",
            }
        ),
    )
    first_name = forms.CharField(
        required=True,
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ІМ'Я",
            }
        ),
    )
    last_name = forms.CharField(
        required=True,
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ПРІЗВИЩЕ",
            }
        ),
    )
    password1 = forms.CharField(
        required=True,
        widget=forms.PasswordInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ПАРОЛЬ",
            }
        ),
    )
    password2 = forms.CharField(
        required=True,
        widget=forms.PasswordInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ПІДТВЕРДІТЬ ПАРОЛЬ",
            }
        ),
    )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "password1", "password2")

    # Перевірка що юзер вже зареєстрований і про це його повідомляє
    def clean_email(self):
        email = self.cleaned_data.get("email")
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("This email is already use")
        return email

    # Якщо всі перевірки пройдено, зберігаємо
    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            user.save()
        return user


# Авторизація
class CustomUserLoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Email",
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "EMAIL",
            }
        ),
    )
    password = forms.CharField(
        label="Пароль",
        widget=forms.PasswordInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ПАРОЛЬ",
            }
        ),
    )

    def clean(self):
        email = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        # Перевірка введениз паролю і емейл
        if email and password:
            self.user_cache = authenticate(self.request, email=email, password=password)
            if self.user_cache is None:
                raise forms.ValidationError("Invalid email or password")
            # Якщо аккаунтбуло деактивовано, перевірка і вивід повідомлення
            elif not self.user_cache.is_active:
                raise forms.ValidationError("This account was inactive")
        return self.cleaned_data


class CustomUserUpdateForm(forms.ModelForm):
    # Перевірка на правильність введених спец символів і вивід повідомлення
    phone = forms.CharField(
        required=False,
        validators=[RegexValidator(r"^\+?1?\d{9,15}$", "Enter a valid phone number.")],
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ТЕЛЕФОН",
            }
        ),
    )
    first_name = forms.CharField(
        required=True,
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ІМ'Я",
            }
        ),
    )
    last_name = forms.CharField(
        required=True,
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "ПРІЗВИЩЕ",
            }
        ),
    )
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(
            attrs={
                "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                "placeholder": "EMAIL",
            }
        ),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "company",
            "address1",
            "address2",
            "city",
            "country",
            "province",
            "postal_code",
            "phone",
        )
        widgets = {
            "company": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "КОМПАНІЯ",
                }
            ),
            "address1": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "АДРЕСА (РЯДОК 1)",
                }
            ),
            "address2": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "АДРЕСА (РЯДОК 2)",
                }
            ),
            "city": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "МІСТО",
                }
            ),
            "country": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "КРАЇНА",
                }
            ),
            "province": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "ОБЛАСТЬ",
                }
            ),
            "postal_code": forms.TextInput(
                attrs={
                    "class": "dotted-input w-full py-3 text-sm font-medium text-gray-900 placeholder-gray-500",
                    "placeholder": "ПОШТОВИЙ ІНДЕКС",
                }
            ),
        }

    def clean_email(self):
        email = self.cleaned_data.get("email")
        # Перевірка при зміні мейлу, що той на який змінюють не зайнятий
        if (
            email
            and User.objects.filter(email=email).exclude(id=self.instance.id).exists()
        ):
            raise forms.ValidationError("This email is alredy use.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("email"):
            cleaned_data["email"] = self.instance.email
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

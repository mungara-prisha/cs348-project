from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db import connection

from .models import Description


def choices_from_sql(sql, empty_label):
    cursor = connection.cursor()
    cursor.execute(sql)
    rows = cursor.fetchall()
    return [("", empty_label)] + [(row_id, label) for row_id, label in rows]


# queries for each dropdown
NAME_CHOICES_SQL = "SELECT id, text FROM hello_name"
REGION_CHOICES_SQL = "SELECT id, name FROM hello_region"
COUNTRY_CHOICES_SQL = "SELECT id, name FROM hello_country"


def id_choice_field(label, required=True):
    """A dropdown whose value comes back as a whole number (an id), or None if left blank."""
    return forms.TypedChoiceField(label=label, required=required, coerce=int, empty_value=None)


# ---------- Accounts ----------

class SignUpForm(UserCreationForm):
    """Django's built-in sign-up form (username + password twice), plus a country."""
    country = id_choice_field("Where are you from?")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Runs every time the form is created, so new countries show up immediately.
        self.fields["country"].choices = choices_from_sql(COUNTRY_CHOICES_SQL, "Choose your country")


class ProfileForm(forms.Form):
    """Lets a logged-in user set or change their country."""
    country = id_choice_field("Where are you from?")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["country"].choices = choices_from_sql(COUNTRY_CHOICES_SQL, "Choose your country")


class DescriptionForm(forms.Form):
    """Form for adding or editing a one-word description of a name."""

    # The user types the name; the view finds or creates the hello_name row.
    name_text = forms.CharField(label="Name", max_length=100)
    word = forms.CharField(
        label="Your one word", max_length=50,
        help_text="The first single word that comes to mind for this name.")
    # The four answers are fixed in the model (not stored in a table), so no query is needed.
    connection = forms.ChoiceField(
        label="Your connection to this name",
        choices=Description.Connection.choices,
        widget=forms.RadioSelect,
    )

    def clean_name_text(self):
        # cleans extra spaces
        text = " ".join(self.cleaned_data["name_text"].split())
        if not text:
            raise forms.ValidationError("Please enter a name.")
        # first letter capitalized 
        return text[0].upper() + text[1:]

    def clean_word(self):
        word = self.cleaned_data["word"].strip().lower()
        if not word or any(ch.isspace() for ch in word):
            raise forms.ValidationError("Please enter exactly one word (no spaces).")
        return word


class SuggestNameForm(forms.Form):
    """Add a name without describing it, so others can give feedback."""
    name_text = forms.CharField(label="Name", max_length=100)

    # Reuse the Describe form's tidying (trim spaces, capitalize the first letter).
    clean_name_text = DescriptionForm.clean_name_text


class ReportForm(forms.Form):
    """Filters for the report page. Every filter is optional."""

    name = id_choice_field("Name", required=False)
    region = id_choice_field("Region", required=False)
    country = id_choice_field("Country", required=False)
    connection = forms.ChoiceField(
        choices=[("", "Any connection")] + Description.Connection.choices, required=False)
    start_date = forms.DateField(
        required=False, label="From",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    end_date = forms.DateField(
        required=False, label="To",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Build the three dropdowns from the database each time the report page loads.
        self.fields["name"].choices = choices_from_sql(NAME_CHOICES_SQL, "Any name")
        self.fields["region"].choices = choices_from_sql(REGION_CHOICES_SQL, "Any region")
        self.fields["country"].choices = choices_from_sql(COUNTRY_CHOICES_SQL, "Any country")

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and start > end:
            raise forms.ValidationError("The 'From' date must be on or before the 'To' date.")
        return cleaned

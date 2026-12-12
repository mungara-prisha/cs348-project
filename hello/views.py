from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import connection, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode

from .forms import DescriptionForm, ProfileForm, ReportForm, SignUpForm, SuggestNameForm
from .models import Description

# Turns stored codes like "have" into labels like "I have this name".
CONNECTION_LABELS = dict(Description.Connection.choices)


# ---------- SQL helpers ----------

def fetch_all(sql, params=()):
    """Run a SELECT and return every row as a dictionary: {"column": value, ...}."""
    cur = connection.cursor()
    cur.execute(sql, params)
    columns = [col[0] for col in cur.description]
    return [dict(zip(columns, row)) for row in cur.fetchall()]


def fetch_one(sql, params=()):
    """Run a SELECT and return the first row as a dictionary, or None if there are no rows."""
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def homepage(request):
    return redirect("name_list")


# ---------- Accounts ----------

def signup(request):
    """Create an account (Django's auth_user table) and its Profile row with the country."""
    if request.user.is_authenticated:
        return redirect("name_list")

    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()  # Django creates the auth_user row and hashes the password
            with connection.cursor() as cur:
                # Add new user's country and id to Profile table
                cur.execute("INSERT INTO hello_profile (user_id, country_id) VALUES (%s, %s)",
                            [user.id, form.cleaned_data["country"]])
        login(request, user)  # log the new user in right away
        return redirect("name_list")

    return render(request, "hello/signup.html", {"form": form})


@login_required
def profile(request):
    """Set or change the logged-in user's country."""
    current = fetch_one("SELECT country_id FROM hello_profile WHERE user_id = %s",
                        [request.user.id])

    if request.method == "POST":
        form = ProfileForm(request.POST)
        if form.is_valid():
            country_id = form.cleaned_data["country"]
            cur = connection.cursor()
            # Update country_id in Profile table for the currently logged in user
            cur.execute("UPDATE hello_profile SET country_id = %s WHERE user_id = %s",
                            [country_id, request.user.id])
                # no profile row yet - mostly for admin
            if cur.rowcount == 0: 
                cur.execute("INSERT INTO hello_profile (user_id, country_id) VALUES (%s, %s)",
                            [request.user.id, country_id])
            # Only follow "next" if it points to a page on this site.
            next_url = request.GET.get("next")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect("name_list")
    else:
        form = ProfileForm(initial={"country": current["country_id"] if current else None})

    return render(request, "hello/profile.html", {"form": form, "has_profile": current is not None})



def name_list(request):
    names = fetch_all("""
        SELECT n.id, n.text, COUNT(d.id) AS num_descriptions
        FROM hello_name n
        LEFT JOIN hello_description d ON d.name_id = n.id
        GROUP BY n.id, n.text
    """)
    # Names nobody has described yet, newest first.
    needs_feedback = fetch_all("""
        SELECT n.id, n.text
        FROM hello_name n
        LEFT JOIN hello_description d ON d.name_id = n.id
        GROUP BY n.id, n.text
        HAVING COUNT(d.id) = 0
        ORDER BY n.created_at DESC
    """)
    return render(request, "hello/name_list.html", {"names": names, "needs_feedback": needs_feedback})


def name_detail(request, name_id):
    name = fetch_one("SELECT id, text FROM hello_name WHERE id = %s", [name_id])
    if name is None:
        raise Http404("Name not found")

    descriptions = fetch_all("""
        SELECT d.id, d.word, d.user_id, u.username, c.name AS country_name
        FROM hello_description d
        JOIN auth_user u ON u.id = d.user_id
        LEFT JOIN hello_profile p ON p.user_id = d.user_id
        LEFT JOIN hello_country c ON c.id = p.country_id
        WHERE d.name_id = %s
        ORDER BY d.created_at DESC
    """, [name_id])

    have_count = fetch_one("""
        SELECT COUNT(*) as count
        FROM hello_description
        WHERE name_id = %s AND connection = 'have';
    """, [name_id])["count"]

    know_count = fetch_one("""
        SELECT COUNT(*) as count
        FROM hello_description 
        WHERE name_id = %s AND connection = 'know';

    """, [name_id])["count"]

    top_words = fetch_all("""
        SELECT word, COUNT(*) AS count
        FROM hello_description
        WHERE name_id = %s
        GROUP BY word
        ORDER BY count DESC, word
        LIMIT 5
    """, [name_id])

    # edit vs describe
    my_description = None
    if request.user.is_authenticated:
        my_description = fetch_one(
            "SELECT id FROM hello_description WHERE name_id = %s AND user_id = %s",
            [name_id, request.user.id])

    # who suggested?
    suggested = fetch_one("""
        SELECT n.added_by_id, u.username AS added_by
        FROM hello_name n
        LEFT JOIN auth_user u ON u.id = n.added_by_id
        WHERE n.id = %s
    """, [name_id])

    return render(request, "hello/name_detail.html", {
        "name": name,
        "descriptions": descriptions,
        "have_count": have_count,
        "know_count": know_count,
        "top_words": top_words,
        "my_description": my_description,
        "added_by": suggested["added_by"],
        # You can delete a name only if you suggested it and nobody has described it yet
        "can_delete": (request.user.is_authenticated
                       and suggested["added_by_id"] == request.user.id
                       and not descriptions),
    })


@login_required
def suggest_name(request):
    """Add a name so others can describe it. If it already exists, go to its page instead."""
    form = SuggestNameForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        text = form.cleaned_data["name_text"]

        # Check if name is already in table
        with transaction.atomic():
            cur = connection.cursor()
            cur.execute("SELECT id FROM hello_name WHERE LOWER(text) = LOWER(%s)", [text])
            row = cur.fetchone()
            if row:
                name_id = row[0]  
            else:
                now = connection.ops.adapt_datetimefield_value(timezone.now())
                cur.execute("INSERT INTO hello_name (text, added_by_id, created_at) VALUES (%s, %s, %s)",
                            [text, request.user.id, now])
                name_id = cur.lastrowid
        return redirect("name_detail", name_id=name_id)

    return render(request, "hello/suggest_name.html", {"form": form})


@login_required
def name_delete(request, name_id):
    """Delete a name you suggested, but only while it has no descriptions."""
    # The WHERE clause enforces both rules, so the query finds nothing otherwise.
    name = fetch_one("""
        SELECT n.id, n.text
        FROM hello_name n
        WHERE n.id = %s AND n.added_by_id = %s
          AND NOT EXISTS (SELECT 1 FROM hello_description d WHERE d.name_id = n.id)
    """, [name_id, request.user.id])
    if name is None:
        raise Http404("Name not found")

    if request.method == "POST":
        cur = connection.cursor()
        cur.execute("""DELETE FROM hello_name
                WHERE id = %s AND added_by_id = %s
                AND NOT EXISTS (SELECT 1 FROM hello_description d WHERE d.name_id = hello_name.id)
            """, [name_id, request.user.id])
        return redirect("name_list")

    return render(request, "hello/name_confirm_delete.html", {"name": name})

@login_required
def description_form(request, description_id=None):
    """Add a new description (no id) or edit one of your own (with an id)."""

    # Fetches first, if no profile in table (usually for admin), redirect to set country
    profile_id = fetch_one("SELECT id FROM hello_profile WHERE user_id = %s", [request.user.id])
    if profile_id is None:
        return redirect(f"{reverse('profile')}?{urlencode({'next': request.get_full_path()})}")

    description = None
    if description_id is None:
        # Lets a link like /describe/?name=Maya pre-fill the name box.
        initial = {"name_text": request.GET.get("name", "")}
    else:
        # Fetches description of only the logged in user and relevant name
        description = fetch_one("""
            SELECT d.id, d.word, d.connection, d.name_id, n.text AS name_text
            FROM hello_description d
            JOIN hello_name n ON n.id = d.name_id
            WHERE d.id = %s AND d.user_id = %s
        """, [description_id, request.user.id])
        if description is None:
            raise Http404("Description not found")
        initial = {
            "name_text": description["name_text"],
            "word": description["word"],
            "connection": description["connection"],
        }

    if request.method == "POST":
        form = DescriptionForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            with transaction.atomic():
                cur = connection.cursor()
                # Find the name, ignoring capitalization
                cur.execute("SELECT id FROM hello_name WHERE LOWER(text) = LOWER(%s)",
                            [data["name_text"]])
                row = cur.fetchone()
                if row:
                    name_id = row[0]
                else:
                    # add to supporting table if new
                    cur.execute("INSERT INTO hello_name (text, added_by_id, created_at) VALUES (%s, %s, %s)",
                                [data["name_text"], request.user.id,
                                 connection.ops.adapt_datetimefield_value(timezone.now())])
                    name_id = cur.lastrowid

                # One description per person per name - checks violations
                cur.execute("""
                    SELECT id FROM hello_description
                    WHERE user_id = %s AND name_id = %s AND id != %s
                """, [request.user.id, name_id, description["id"] if description else 0])
                duplicate = cur.fetchone()

                # Add or update description
                if not duplicate:
                    if description is None:
                        now = connection.ops.adapt_datetimefield_value(timezone.now())
                        cur.execute("""
                            INSERT INTO hello_description (word, connection, created_at, name_id, user_id)
                            VALUES (%s, %s, %s, %s, %s)
                        """, [data["word"], data["connection"], now, name_id, request.user.id])
                    else:
                        cur.execute("""
                            UPDATE hello_description
                            SET word = %s, connection = %s, name_id = %s
                            WHERE id = %s AND user_id = %s
                        """, [data["word"], data["connection"], name_id,
                              description["id"], request.user.id])

                if duplicate:
                    transaction.set_rollback(True)

            if duplicate:
                form.add_error(None, f"You've already described {data['name_text']}. "
                                     "Edit that description instead.")
            else:
                return redirect("name_detail", name_id=name_id)
    else:
        form = DescriptionForm(initial=initial)

    return render(request, "hello/description_form.html", {
        "form": form,
        "description": description,
    })


@login_required
def description_delete(request, description_id):
    """Show a confirmation page; delete only when the form is submitted (POST)."""
    # Finds description of currently logged in user and relevant name
    description = fetch_one("""
        SELECT d.id, d.word, d.name_id, n.text AS name_text, c.name AS country_name
        FROM hello_description d
        JOIN hello_name n         ON n.id = d.name_id
        LEFT JOIN hello_profile p ON p.user_id = d.user_id
        LEFT JOIN hello_country c ON c.id = p.country_id
        WHERE d.id = %s AND d.user_id = %s
    """, [description_id, request.user.id])
    if description is None:
        raise Http404("Description not found")

    if request.method == "POST":
        cur = connection.cursor()
        cur.execute("DELETE FROM hello_description WHERE id = %s AND user_id = %s",
                        [description_id, request.user.id])
        return redirect("name_detail", name_id=description["name_id"])

    return render(request, "hello/description_confirm_delete.html", {
        "description": description,
    })


REPORT_FROM = """
    FROM hello_description d
    JOIN hello_name n         ON n.id = d.name_id
    JOIN auth_user u          ON u.id = d.user_id
    LEFT JOIN hello_profile p ON p.user_id = d.user_id
    LEFT JOIN hello_country c ON c.id = p.country_id
    LEFT JOIN hello_region r  ON r.id = c.region_id
"""


def build_where(conditions):
    """Turn ["a = %s", "b = %s"] into "WHERE a = %s AND b = %s" (or "" if empty)."""
    return "WHERE " + " AND ".join(conditions) if conditions else ""


def report(request):
    """Filter descriptions and show matching rows plus statistics."""
    form = ReportForm(request.GET or None)

    # Builds the WHERE clause for the SQL queries to avoid repeating code and injection

    # Each filled-in filter adds one condition and one value.
    # Values always go in `params`, never directly into the SQL text (prevents SQL injection).
    conditions, params = [], []
    if form.is_bound:
        if form.is_valid():
            f = form.cleaned_data
            if f["name"]:
                conditions.append("d.name_id = %s")
                params.append(f["name"])
            if f["region"]:
                conditions.append("c.region_id = %s")
                params.append(f["region"])
            if f["country"]:
                conditions.append("p.country_id = %s")
                params.append(f["country"])
            if f["connection"]:
                conditions.append("d.connection = %s")
                params.append(f["connection"])
            if f["start_date"]:
                conditions.append("DATE(d.created_at) >= %s")
                params.append(f["start_date"].isoformat())
            if f["end_date"]:
                conditions.append("DATE(d.created_at) <= %s")
                params.append(f["end_date"].isoformat())
        else:
            conditions.append("1 = 0")  # invalid filters: show the errors and match nothing

    where_sql = build_where(conditions)

    # Get descriptions
    descriptions = fetch_all(f"""
        SELECT d.id, d.word, d.connection, d.created_at, d.name_id, u.username,
               n.text AS name_text, c.name AS country_name, r.name AS region_name
        {REPORT_FROM}
        {where_sql}
    """, params)
    for d in descriptions:
        # Adds description of the connection label for readability
        d["connection_label"] = CONNECTION_LABELS.get(d["connection"], d["connection"])


    #In order:
    # total number of matching descriptions
    # number of distinct words used
    # number of distinct countries represented
    # number of distinct names described
    # number of distinct people who wrote descriptions
    # average number of descriptions per name
    stats = fetch_one(f"""
        SELECT COUNT(*)                                   AS total,
               COUNT(DISTINCT d.word)                     AS distinct_words,
               COUNT(DISTINCT p.country_id)               AS num_countries,
               COUNT(DISTINCT d.name_id)                  AS num_names,
               COUNT(DISTINCT d.user_id)                  AS num_people,
               COUNT(*) * 1.0 / COUNT(DISTINCT d.name_id) AS avg_per_name
        {REPORT_FROM}
        {where_sql}
    """, params)

    top_words = fetch_all(f"""
        SELECT d.word, COUNT(*) AS count
        {REPORT_FROM}
        {where_sql}
        GROUP BY d.word
        ORDER BY count DESC, d.word
        LIMIT 5
    """, params)

    # How many descriptions came from each kind of connection, plus that group's top word.
    counts = {row["connection"]: row["count"] for row in fetch_all(f"""
        SELECT d.connection, COUNT(*) AS count
        {REPORT_FROM}
        {where_sql}
        GROUP BY d.connection
    """, params)}

    total = stats["total"]
    breakdown = []
    for value, label in Description.Connection.choices:
        count = counts.get(value, 0)
        top = fetch_one(f"""
            SELECT d.word, COUNT(*) AS count
            {REPORT_FROM}
            {build_where(conditions + ["d.connection = %s"])}
            GROUP BY d.word
            ORDER BY count DESC, d.word
            LIMIT 1
        """, params + [value])
        breakdown.append({
            "label": label,
            "count": count,
            "percent": round(100 * count / total) if total else 0,
            "top_word": top["word"] if top else None,
        })

    return render(request, "hello/report.html", {
        "form": form,
        "descriptions": descriptions,
        "stats": stats,
        "top_words": top_words,
        "breakdown": breakdown,
    })
